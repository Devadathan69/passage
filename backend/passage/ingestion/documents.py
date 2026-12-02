"""Bounded deterministic readers for procurement evidence."""

import csv
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from email import policy
from email.parser import BytesParser
from email.utils import parsedate_to_datetime
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

from passage.application.errors import unavailable
from passage.contracts.common import TimeInterval
from passage.contracts.evidence import (
    EvidenceLocator,
    PageLocator,
    RowLocator,
    TextSpan,
    WholeArtifact,
)
from passage.storage.validation import validate_workbook

from .native import run_parser

MAX_ROWS = 5_000
MAX_COLUMNS = 100
MAX_PAGES = 50
MAX_TEXT_LENGTH = 250_000
PURCHASE_HEADERS = ("order_reference", "line_reference", "asset_tag", "supplier", "quantity")
MONTHS = {
    name: i
    for i, name in enumerate(
        "january february march april may june july august september october november december".split(),
        1,
    )
}
MONTHS.update({month[:3]: index for month, index in list(MONTHS.items())})
DATE = re.compile(
    r"(?<![\w\d])(?:"
    r"(?P<iso>\d{4}-\d{2}-\d{2})(?:T(?P<iso_time>\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?)"
    r"(?P<iso_zone>Z|[+-]\d{2}:?\d{2})?)?"
    r"|(?P<day>\d{1,2})[ \t]+(?P<month>[A-Za-z]{3,9})[ \t]+(?P<year>\d{4})"
    r"(?:[ \t]+at[ \t]+(?P<clock>\d{1,2}:\d{2})"
    r"(?:[ \t]+(?P<zone>IST|UTC|Z|[+-]\d{2}:?\d{2}))?)?"
    r")(?![\w\d])",
    re.IGNORECASE,
)
ARRIVAL_CLAUSE = re.compile(
    r"(?:"
    r"(?:the\s+)?(?:(?:updated|current)\s+)?"
    r"(?:eta|(?:estimated|expected|revised|updated)\s+arrival"
    r"(?:\s+date)?|arrival\s+estimate)(?:\s+for\s+[^:;!?]{1,200})?\s*(?:is(?:\s+on)?|:|=)"
    r"|(?:PO|ASSET)-[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*"
    r"(?:\s+for\s+equipment\s+ASSET-[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*)?"
    r"\s+is\s+expected(?:\s+to\s+arrive)?\s+on"
    r")",
    re.IGNORECASE,
)


SUPERSEDED_ESTIMATE = re.compile(
    r"\b(?:withdrawn|superseded|cancel(?:l)?ed|no longer valid"
    r"|(?:original|initial|previous|prior|former)\s+(?:eta|arrival|delivery))\b",
    re.IGNORECASE,
)


def arrival_clause(match: re.Match[str]) -> str | None:
    line = match.string
    if line.lstrip().startswith(">"):
        return None
    clause = re.split(r"[.!?;]\s+", line[: match.start()])[-1].strip()
    return clause if ARRIVAL_CLAUSE.fullmatch(clause) else None


@dataclass(frozen=True)
class ProcurementRow:
    order_reference: str
    line_reference: str
    asset_tag: str
    supplier: str
    quantity: int
    locator: RowLocator


@dataclass(frozen=True)
class TextSource:
    text: str
    locator: EvidenceLocator
    raw: str | None = None

    def locate(self, start: int, end: int) -> EvidenceLocator:
        if self.raw is None:
            return self.locator
        span = self.text[start:end]
        index = self.raw.find(span)
        if index < 0 or self.raw.find(span, index + len(span)) >= 0:
            return self.locator
        # The evidence panel indexes the original UTF-8 text with browser string offsets.
        start = len(self.raw[:index].encode("utf-16-le")) // 2
        return TextSpan(
            type="text_span", start=start, end=start + len(span.encode("utf-16-le")) // 2
        )


@dataclass(frozen=True)
class ArrivalDate:
    expected_at: datetime | None = None
    expected_interval: TimeInterval | None = None


def _headers(cells: Iterable[object]) -> list[str]:
    return [str(cell or "").strip().lower() for cell in cells]


def _rows(records: Iterable[tuple[int, list]], sheet: str | None = None) -> list[ProcurementRow]:
    rows = iter(records)
    _, header_cells = next(rows, (1, []))
    headers = _headers(header_cells)
    if (
        len(headers) > MAX_COLUMNS
        or len(headers) != len(set(headers))
        or not set(PURCHASE_HEADERS) <= set(headers)
    ):
        raise ValueError(
            "Purchase data requires unique order, line, asset, supplier and quantity columns."
        )
    positions = [headers.index(field) for field in PURCHASE_HEADERS]
    results = []
    for index, cells in rows:
        if index > MAX_ROWS + 1:
            raise ValueError("Purchase data exceeds the supported row limit.")
        if all(cell is None or str(cell).strip() == "" for cell in cells):
            continue
        if len(cells) != len(headers):
            raise ValueError("Purchase row length differs from its header.")
        order, line, asset, supplier, quantity = (
            str(cells[position]).strip() if cells[position] is not None else ""
            for position in positions
        )
        if not all((order, line, asset, supplier)) or any(
            len(value) > 200 for value in (order, line, asset, supplier)
        ):
            raise ValueError(
                "Purchase rows require bounded, nonempty identifiers and supplier names."
            )
        amount = int(quantity)
        if not 0 < amount <= 1_000_000:
            raise ValueError(
                "Purchase quantity must be a positive integer within the supported range."
            )
        results.append(
            ProcurementRow(
                order, line, asset, supplier, amount, RowLocator(type="row", row=index, sheet=sheet)
            )
        )
    if not results:
        raise ValueError("Purchase data contains no populated rows.")
    return results


def purchase_rows(content: bytes, mime_type: str, sheet: str | None = None) -> list[ProcurementRow]:
    if mime_type == "text/csv":
        if sheet is not None:
            raise ValueError("CSV input has no sheet names.")
        reader = csv.reader(StringIO(content.decode("utf-8-sig"), newline=""), strict=True)

        def records():
            index = reader.line_num + 1
            for cells in reader:
                yield index, cells
                index = reader.line_num + 1

        return _rows(records())

    validate_workbook(content)
    try:
        from openpyxl import load_workbook
        from openpyxl.utils.exceptions import InvalidFileException
    except ImportError as error:
        raise unavailable() from error

    try:
        workbook = load_workbook(
            BytesIO(content), read_only=True, data_only=False, keep_links=False
        )
        try:
            if sheet is not None and sheet not in workbook.sheetnames:
                raise ValueError("The requested worksheet does not exist.")
            worksheets = [workbook[sheet]] if sheet else workbook.worksheets
            supported = []
            for worksheet in worksheets:
                if (worksheet.max_column or 0) > MAX_COLUMNS:
                    raise ValueError("Worksheet exceeds the supported column limit.")
                headers = next(
                    worksheet.iter_rows(max_row=1, max_col=MAX_COLUMNS, values_only=True), ()
                )
                if set(PURCHASE_HEADERS) <= set(_headers(headers)):
                    supported.append(worksheet)
            if len(supported) != 1:
                raise ValueError("Select exactly one worksheet with supported purchase columns.")
            selected = supported[0]
            width = selected.max_column
            if not width:
                header = next(
                    selected.iter_rows(max_row=1, max_col=MAX_COLUMNS, values_only=True), ()
                )
                width = max(i for i, value in enumerate(header, 1) if value is not None)
            rows = selected.iter_rows(max_col=width)
            return _rows(
                (
                    (index, [_literal_cell(cell) for cell in cells])
                    for index, cells in enumerate(rows, 1)
                ),
                selected.title,
            )
        finally:
            workbook.close()
    except (InvalidFileException, KeyError, OSError, TypeError, SyntaxError) as error:
        raise ValueError("Workbook could not be parsed as supported tabular data.") from error


def _literal_cell(cell):
    if cell.data_type == "f":
        raise ValueError("Purchase data accepts literal cell values only.")
    return cell.value


def email_source(
    content: bytes,
) -> tuple[list[TextSource], datetime | None, EvidenceLocator | None]:
    message = BytesParser(policy=policy.default).parsebytes(content)
    body = message.get_body(preferencelist=("plain",))
    if message.defects or body is None or body.defects:
        raise ValueError("Supply a supported RFC822 message with a plain-text body.")
    body_text = body.get_content()
    if not isinstance(body_text, str) or len(body_text) > MAX_TEXT_LENGTH:
        raise ValueError("Email body exceeds the supported text limit.")
    dates = message.get_all("Date", [])
    if len(dates) > 1:
        raise ValueError("Email Date must identify a single sender timestamp.")
    timestamp = parsedate_to_datetime(dates[0]) if dates else None
    if timestamp is not None and timestamp.utcoffset() is None:
        raise ValueError("Email Date must provide an explicit timezone.")
    raw = content.decode("utf-8-sig", errors="replace")
    date_header = re.search(r"^Date:[ \t]*[^\r\n]+(?:\r?\n[ \t]+[^\r\n]*)*", raw, re.I | re.M)
    locator = (
        TextSource(raw, WholeArtifact(), raw).locate(date_header.start(), date_header.end())
        if timestamp is not None and date_header
        else None
    )
    return [TextSource(body_text, WholeArtifact(), raw)], timestamp, locator


def pdf_source(content: bytes) -> list[TextSource]:
    with TemporaryDirectory() as directory:
        path = Path(directory)
        (path / "source.pdf").write_bytes(content)
        run_parser("pdf", path)
        pages = json.loads((path / "result.json").read_text(encoding="utf-8"))
    return [
        TextSource(text, PageLocator(type="page", page=index))
        for index, text in enumerate(pages, 1)
    ]


def read_pdf_pages(path: Path) -> list[str]:
    import pymupdf

    sources: list[str] = []
    remaining = MAX_TEXT_LENGTH
    with pymupdf.open(path, filetype="pdf") as document:
        if not document.is_pdf or document.needs_pass or document.page_count > MAX_PAGES:
            raise ValueError("Use a readable PDF of no more than 50 pages.")
        for page in document:
            text = page.get_text("text")
            remaining -= len(text)
            if remaining < 0:
                raise ValueError("PDF exceeds the supported extracted text limit.")
            sources.append(text)
    if not any(text.strip() for text in sources):
        raise ValueError("Supply a PDF with selectable text.")
    return sources


def read_arrival(match: re.Match[str], project_timezone: str) -> ArrivalDate:
    iso, iso_time, iso_zone, day, month, year, clock, zone = match.groups()
    local_zone = ZoneInfo(project_timezone)
    if iso:
        calendar_date = date.fromisoformat(iso)
    else:
        month_number = MONTHS.get(month.lower())
        if month_number is None:
            raise ValueError("Unknown month in ETA.")
        calendar_date = date(int(year), month_number, int(day))
    wall_time = iso_time or clock
    tail = match.string[match.end() :].strip()
    if wall_time is None:
        tail = re.sub(r"^,\s+local time(?=$|\.)", "", tail, flags=re.IGNORECASE)
    if tail and not re.match(r"^\.(?:\s|$)", tail):
        raise ValueError("ETA contains an unsupported qualifier or time format.")
    if wall_time is None:
        start = datetime.combine(calendar_date, time.min, local_zone)
        end = datetime.combine(calendar_date + timedelta(days=1), time.min, local_zone)
        return ArrivalDate(expected_interval=TimeInterval(start=start, end=end))
    zone = (iso_zone or zone or "").upper()
    hours = wall_time.split(":")[0].zfill(2)
    wall_time = hours + wall_time[wall_time.index(":") :]
    if zone in {"UTC", "Z"}:
        return ArrivalDate(expected_at=datetime.fromisoformat(f"{calendar_date}T{wall_time}+00:00"))
    if zone.startswith(("+", "-")):
        if int(zone[1:3]) > 23 or int(zone[-2:]) > 59:
            raise ValueError("ETA contains an invalid UTC offset.")
        return ArrivalDate(expected_at=datetime.fromisoformat(f"{calendar_date}T{wall_time}{zone}"))
    if zone == "IST" and project_timezone not in {"Asia/Kolkata", "Asia/Calcutta"}:
        raise ValueError("ETA timezone was ambiguous.")
    moment = datetime.combine(calendar_date, time.fromisoformat(wall_time), local_zone)
    if moment.utcoffset() != moment.replace(fold=1).utcoffset() or moment.astimezone(
        UTC
    ).astimezone(local_zone).replace(tzinfo=None) != moment.replace(tzinfo=None):
        raise ValueError("ETA needs an explicit offset for this local time.")
    return ArrivalDate(expected_at=moment)
