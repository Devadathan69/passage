"""Normalize the supported continuous-calendar schedule table."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from passage.contracts.evidence import RowLocator

from .identity import reference_key
from .source_tables import decimal_cell, table_rows, text_cell, timestamp_cell

REQUIRED = {"activity_id", "name", "start"}
OPTIONAL = {
    "finish",
    "duration_s",
    "predecessors",
    "asset_tag",
    "ifc_global_id",
    "fixed",
    "milestone",
    "lag_s",
    "dependency_type",
    "calendar",
    "timezone",
}
CALENDAR = "CONTINUOUS_DAY"


@dataclass(frozen=True)
class ScheduleRow:
    identifier: str
    name: str
    start: datetime
    finish: datetime
    duration_s: float
    predecessors: tuple[str, ...]
    lag_s: float
    asset_tag: str
    ifc_global_id: str
    fixed: bool
    milestone: bool
    locator: RowLocator


def _flag(value: object) -> bool:
    if isinstance(value, bool):
        return value
    flag = text_cell(value).casefold()
    if flag not in {"", "false", "true"}:
        raise ValueError("Schedule flags must use true or false.")
    return flag == "true"


def schedule_rows(
    content: bytes, mime_type: str, sheet: str | None, timezone: str
) -> list[ScheduleRow]:
    results = []
    for locator, row in table_rows(content, mime_type, sheet, REQUIRED, OPTIONAL):
        identifier = text_cell(row["activity_id"])
        name = text_cell(row["name"])
        if not identifier or ";" in identifier or not name:
            raise ValueError("Schedule records require an activity ID and name.")
        if text_cell(row.get("calendar")).upper() not in {"", CALENDAR}:
            raise ValueError("Only a continuous-day calendar is supported.")
        if text_cell(row.get("dependency_type")).upper() not in {"", "FS"}:
            raise ValueError("Only finish-to-start dependencies are supported.")

        source_tz = text_cell(row.get("timezone")) or timezone
        try:
            ZoneInfo(source_tz)
        except ZoneInfoNotFoundError as error:
            raise ValueError("Supply a supported IANA schedule timezone.") from error
        start = timestamp_cell(row["start"], source_tz)
        duration_cell = row.get("duration_s")
        duration = decimal_cell(duration_cell) if duration_cell not in (None, "") else None
        finish_cell = row.get("finish")
        if finish_cell not in (None, ""):
            finish = timestamp_cell(finish_cell, source_tz)
        elif duration is not None:
            finish = start + timedelta(seconds=duration)
        else:
            raise ValueError("Each activity requires a finish or duration_s.")
        duration_s = (finish - start).total_seconds()
        milestone = _flag(row.get("milestone"))
        if (
            duration_s < 0
            or (duration_s == 0) != milestone
            or (duration is not None and duration != duration_s)
        ):
            raise ValueError("Schedule finish, duration and milestone fields are inconsistent.")
        raw_predecessors = text_cell(row.get("predecessors"), limit=4_000)
        predecessors = (
            tuple(part.strip() for part in raw_predecessors.split(";"))
            if (raw_predecessors)
            else ()
        )
        keys = {reference_key(part) for part in predecessors}
        if (
            "" in keys
            or len(keys) != len(predecessors)
            or reference_key(identifier) in keys
            or any(len(part) > 200 for part in predecessors)
        ):
            raise ValueError("Provide distinct predecessor IDs and no self-dependency.")
        lag_cell = row.get("lag_s")
        lag_s = decimal_cell(lag_cell) if lag_cell not in (None, "") else 0.0
        if lag_s and not predecessors:
            raise ValueError("A precedence lag requires at least one predecessor.")
        if timedelta(seconds=lag_s).total_seconds() != lag_s:
            raise ValueError("Schedule lag exceeds supported time precision.")
        results.append(
            ScheduleRow(
                identifier,
                name,
                start,
                finish,
                duration_s,
                predecessors,
                lag_s,
                text_cell(row.get("asset_tag")),
                text_cell(row.get("ifc_global_id")),
                _flag(row.get("fixed")),
                milestone,
                locator,
            )
        )
    return results
