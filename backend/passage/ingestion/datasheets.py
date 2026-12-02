"""Extract explicitly labeled equipment facts from bounded text and PDF sources."""

import re
from dataclasses import dataclass
from decimal import Decimal
from math import isfinite

from passage.contracts.evidence import EvidenceLocator, WholeArtifact

from .documents import MAX_TEXT_LENGTH, TextSource, pdf_source
from .source_tables import DECIMAL, text_cell

PDF = "application/pdf"
TEXT_FORMATS = {"text/plain", "text/markdown"}
LENGTH_UNITS = {"m": "1", "cm": "0.01", "mm": "0.001", "in": "0.0254", "ft": "0.3048"}
NUMBER = DECIMAL.pattern
DIMENSIONS = re.compile(
    rf"({NUMBER})\s*[x×]\s*({NUMBER})\s*[x×]\s*({NUMBER})\s*(m|cm|mm|in|ft)", re.I
)
LABEL = re.compile(r"([\w ()×-]+):[ \t]*(.*)")
RATINGS = {
    "rated voltage": ("voltage", "V", {"v": "1", "kv": "1000"}),
    "rated current": ("current", "A", {"a": "1", "ka": "1000"}),
    "rated power": ("power", "W", {"w": "1", "kw": "1000"}),
    "rated apparent power": ("apparent_power", "VA", {"va": "1", "kva": "1000"}),
    "rated frequency": ("frequency", "Hz", {"hz": "1"}),
}


@dataclass(frozen=True)
class Datum:
    value: str | float
    raw: str
    locator: EvidenceLocator
    source_unit: str | None = None
    si_unit: str | None = None


class DatasheetReview(ValueError):
    def __init__(self, message: str, locators: tuple[EvidenceLocator, ...]):
        super().__init__(message)
        self.locators = locators


def normalize(raw: str, unit: str, scales: dict[str, str], *, zero_ok: bool = False) -> float:
    if not DECIMAL.fullmatch(raw) or unit.casefold() not in scales:
        raise ValueError("Supply a supported decimal measurement and explicit unit.")
    amount = float(Decimal(raw) * Decimal(scales[unit.casefold()]))
    if not isfinite(amount) or (not zero_ok and amount <= 0):
        raise ValueError("Supply a supported positive measurement.")
    return amount


def _measurement(
    raw: str,
    locator: EvidenceLocator,
    si_unit: str,
    scales: dict[str, str],
    *,
    zero_ok: bool = False,
) -> Datum:
    match = re.fullmatch(rf"({NUMBER})\s*([a-z]+)", raw, re.I)
    if match is None:
        raise ValueError("Supply a decimal measurement with its unit.")
    number, unit = match.groups()
    return Datum(normalize(number, unit, scales, zero_ok=zero_ok), number, locator, unit, si_unit)


def _line_fields(label: str, raw: str, locator: EvidenceLocator) -> dict[str, Datum]:
    if label in {"asset tag", "ifc globalid", "purchase line", "model", "manufacturer"}:
        value = text_cell(raw)
        if not value:
            raise ValueError("Provide a value for each included label.")
        return {label.replace(" ", "_"): Datum(value, raw, locator)}
    for envelope in ("packaged", "installed"):
        if label in {f"{envelope} dimensions (l x w x h)", f"{envelope} dimensions (l × w × h)"}:
            match = DIMENSIONS.fullmatch(raw)
            if match is None:
                raise ValueError("Dimensions require labeled L x W x H and a supported unit.")
            *values, unit = match.groups()
            return {
                f"{envelope}_{axis}": Datum(
                    normalize(value, unit, LENGTH_UNITS), value, locator, unit, "m"
                )
                for axis, value in zip(("length", "width", "height"), values)
            }
    if label == "lateral clearance":
        return {"lateral_clearance": _measurement(raw, locator, "m", LENGTH_UNITS, zero_ok=True)}
    if label in RATINGS:
        field, unit, scales = RATINGS[label]
        return {field: _measurement(raw, locator, unit, scales)}
    return {}


def _sources(content: bytes, mime_type: str) -> list[TextSource]:
    if mime_type == PDF:
        try:
            return pdf_source(content)
        except ValueError as error:
            raise DatasheetReview(
                "Supply a readable PDF with selectable text or have the datasheet transcribed.",
                (WholeArtifact(),),
            ) from error
    if mime_type not in TEXT_FORMATS:
        raise ValueError("Provide a PDF or UTF-8 text datasheet.")
    raw = content.decode("utf-8-sig")
    if len(raw) > MAX_TEXT_LENGTH:
        raise ValueError("The datasheet exceeds the supported text limit.")
    return [TextSource(raw, WholeArtifact(), raw)]


def datasheet_fields(content: bytes, mime_type: str) -> dict[str, Datum]:
    fields = {}
    for source in _sources(content, mime_type):
        offset = 0
        for line in source.text.splitlines(keepends=True):
            text = line.strip()
            match = LABEL.fullmatch(text)
            if match:
                label, raw = match.groups()
                position = offset + len(line) - len(line.lstrip())
                locator = source.locate(position, position + len(text))
                try:
                    found = _line_fields(label.casefold(), raw, locator)
                except ValueError as error:
                    raise DatasheetReview(str(error), (locator,)) from error
                if overlap := fields.keys() & found.keys():
                    previous = fields[min(overlap)]
                    raise DatasheetReview(
                        "Repeated datasheet labels require manual review.",
                        (previous.locator, locator),
                    )
                fields.update(found)
            offset += len(line)
    if (
        not {"asset_tag", "ifc_globalid", "purchase_line"} & fields.keys()
        or not {"model", "packaged_length", "packaged_width", "packaged_height"} <= fields.keys()
    ):
        raise DatasheetReview(
            "Provide an equipment reference, model and explicitly labeled packaged dimensions.",
            (WholeArtifact(),),
        )
    return fields
