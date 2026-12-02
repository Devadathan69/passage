"""Read literal source rows with CSV line or Excel sheet/row provenance."""

import csv
import re
from datetime import UTC, datetime
from io import BytesIO, StringIO
from math import isfinite
from zoneinfo import ZoneInfo

from passage.application.errors import unavailable
from passage.contracts.evidence import RowLocator
from passage.storage.validation import validate_workbook

from .documents import MAX_COLUMNS, MAX_ROWS

CSV = "text/csv"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
TIMESTAMP = re.compile(
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:[0-5]\d)?"
)
DECIMAL = re.compile(r"[0-9]+(?:\.[0-9]+)?")


def text_cell(value: object, *, limit: int = 200) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError("Identifiers and labels must use text cells.")
    value = value.strip()
    if len(value) > limit or (value and not value.isprintable()):
        raise ValueError("A text cell contains unsupported characters or exceeds its limit.")
    return value


def decimal_cell(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError("Use a nonnegative decimal number.")
    if isinstance(value, str) and not DECIMAL.fullmatch(value.strip()):
        raise ValueError("Use a nonnegative decimal number.")
    amount = float(value)
    if not isfinite(amount) or amount < 0:
        raise ValueError("Use a finite nonnegative decimal number.")
    return amount


def timestamp_cell(value: object, timezone: str) -> datetime:
    if isinstance(value, datetime):
        # Excel's date serials do not distinguish a bare date from a midnight instant.
        if value.time() == datetime.min.time():
            raise ValueError("Use a text timestamp with explicit time for Excel midnight.")
        moment = value
    else:
        if not isinstance(value, str) or not TIMESTAMP.fullmatch(value.strip()):
            raise ValueError("Supply an ISO timestamp with a clock time.")
        moment = datetime.fromisoformat(value.strip())
    if moment.utcoffset() is None:
        zone = ZoneInfo(timezone)
        moment = moment.replace(tzinfo=zone)
        if moment.utcoffset() != moment.replace(fold=1).utcoffset():
            raise ValueError("Supply an explicit UTC offset for ambiguous or nonexistent times.")
    return moment.astimezone(UTC)


def table_rows(
    content: bytes,
    mime_type: str,
    sheet: str | None,
    required: set[str],
    optional: set[str],
) -> list[tuple[RowLocator, dict[str, object]]]:
    if mime_type == CSV:
        if sheet is not None:
            raise ValueError("CSV input has no sheet names.")
        reader = csv.reader(StringIO(content.decode("utf-8-sig"), newline=""), strict=True)

        def records():
            line = 1
            for cells in reader:
                yield line, cells
                line = reader.line_num + 1

        return _collect_rows(records(), None, required, optional)
    if mime_type != XLSX:
        raise ValueError("Provide a CSV or XLSX table.")
    return _workbook_rows(content, sheet, required, optional)


def _headers(cells, *, excel: bool = False) -> list[str]:
    fields = [text_cell(value).casefold() for value in cells]
    if excel:
        while fields and not fields[-1]:
            fields.pop()
    return fields


def _valid_fields(headers: list[str], required: set[str], optional: set[str]) -> bool:
    fields = set(headers)
    return (
        len(headers) <= MAX_COLUMNS
        and len(fields) == len(headers)
        and required <= fields <= (required | optional)
    )


def _collect_rows(records, sheet, required, optional):
    records = iter(records)
    _, cells = next(records, (1, []))
    headers = _headers(cells, excel=sheet is not None)
    if not _valid_fields(headers, required, optional):
        raise ValueError("The table must contain unique supported column headers.")
    results = []
    for index, (row, cells) in enumerate(records, 1):
        if index > MAX_ROWS or len(cells) > MAX_COLUMNS:
            raise ValueError("Source table exceeds supported row or column limits.")
        if all(value is None or value == "" for value in cells):
            continue
        if sheet is not None:
            if any(value is not None for value in cells[len(headers) :]):
                raise ValueError("A worksheet contains populated cells without headers.")
            cells = [*cells[: len(headers)], *([None] * (len(headers) - len(cells)))]
        if len(cells) != len(headers):
            raise ValueError("A source row differs in length from its header.")
        results.append((RowLocator(type="row", row=row, sheet=sheet), dict(zip(headers, cells))))
    if not results:
        raise ValueError("The table contains no populated source rows.")
    return results


def _workbook_rows(content, sheet, required, optional):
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
            worksheets = [workbook[sheet]] if sheet is not None else workbook.worksheets
            selected = []
            for worksheet in worksheets:
                if (worksheet.max_column or 0) > MAX_COLUMNS:
                    continue
                worksheet.reset_dimensions()
                header = next(worksheet.iter_rows(max_row=1, values_only=True), ())
                try:
                    headers = _headers(header, excel=True)
                except ValueError:
                    continue
                if _valid_fields(headers, required, optional):
                    selected.append(worksheet)
            if len(selected) != 1:
                raise ValueError("Select exactly one worksheet with supported columns.")
            worksheet = selected[0]

            def records():
                for index, cells in enumerate(worksheet.iter_rows(), 1):
                    if any(cell.data_type in {"f", "e"} for cell in cells):
                        raise ValueError("Worksheet imports accept literal cell values only.")
                    yield index, [cell.value for cell in cells]

            return _collect_rows(records(), worksheet.title, required, optional)
        finally:
            workbook.close()
    except (InvalidFileException, KeyError, OSError, TypeError, SyntaxError) as error:
        raise ValueError("Workbook could not be parsed as supported tabular data.") from error
