"""Date/time helpers: timezone conversion, ISO serialization and axis ticks.

The core stores date columns as ``numpy.datetime64[ns]`` *wall-clock* values
(naive).  A column's ``timezone`` attribute says which zone that wall clock
belongs to, so an epoch/UTC value is obtained by subtracting the zone offset.
All epoch values exchanged with the UI, bridge and exporters are float seconds
since the Unix epoch (UTC).
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import numpy as np

DATE_TICK_LOCATORS = ("auto", "days", "weeks", "months")
MISSING_DATE_POLICIES = ("skip_report", "gap", "zero")

_OFFSET_RE = re.compile(
    r"^(?:UTC|GMT)?\s*([+-])\s*(\d{1,2})(?::?(\d{2}))?$", re.IGNORECASE
)

_MONTHS = {
    "en-gb": [
        "Jan",
        "Feb",
        "Mar",
        "Apr",
        "May",
        "Jun",
        "Jul",
        "Aug",
        "Sep",
        "Oct",
        "Nov",
        "Dec",
    ],
    "en-us": [
        "Jan",
        "Feb",
        "Mar",
        "Apr",
        "May",
        "Jun",
        "Jul",
        "Aug",
        "Sep",
        "Oct",
        "Nov",
        "Dec",
    ],
    "de": [
        "Jan",
        "Feb",
        "Mär",
        "Apr",
        "Mai",
        "Jun",
        "Jul",
        "Aug",
        "Sep",
        "Okt",
        "Nov",
        "Dez",
    ],
    "fr": [
        "janv.",
        "févr.",
        "mars",
        "avr.",
        "mai",
        "juin",
        "juil.",
        "août",
        "sept.",
        "oct.",
        "nov.",
        "déc.",
    ],
}


def resolve_timezone(name: str | tzinfo | None) -> tzinfo:
    """Resolve a timezone name / fixed-offset token / tzinfo to a ``tzinfo``."""
    if isinstance(name, tzinfo):
        return name
    text = str(name or "").strip()
    if not text or text.lower() in ("utc", "gmt", "z", "zulu"):
        return timezone.utc
    match = _OFFSET_RE.match(text)
    if match:
        sign = 1 if match.group(1) == "+" else -1
        hours = int(match.group(2))
        minutes = int(match.group(3) or 0)
        return timezone(sign * timedelta(hours=hours, minutes=minutes))
    if text.lower() == "local":
        local = datetime.now().astimezone().tzinfo
        return local or timezone.utc
    try:
        return ZoneInfo(text)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"unknown timezone {name!r}") from exc


def timezone_label(tz_or_name: str | tzinfo | None) -> str:
    """Short human label such as ``"UTC+05:30"`` for a timezone."""
    tz = resolve_timezone(tz_or_name)
    if isinstance(tz, timezone):
        offset = tz.utcoffset(None) or timedelta(0)
    else:
        offset = datetime.now(tz).utcoffset() or timedelta(0)
    total = int(offset.total_seconds())
    sign = "+" if total >= 0 else "-"
    total = abs(total)
    hours, rem = divmod(total, 3600)
    minutes = rem // 60
    return f"UTC{sign}{hours:02d}:{minutes:02d}"


def parse_datetime_value(value: Any) -> datetime | None:
    """Best-effort conversion of a cell to a datetime (naive or aware).

    ``None``/NaT/empty text become ``None``.  Strings may be ISO-8601 (with or
    without an offset/``Z``) or common date spellings.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    if isinstance(value, np.datetime64):
        if np.isnat(value):
            return None
        # Convert via UTC ns and strip to Python datetime (keeps sub-second).
        ns = int(value.astype("datetime64[ns]").astype(np.int64))
        seconds, rem = divmod(ns, 1_000_000_000)
        return datetime(1970, 1, 1) + timedelta(
            seconds=seconds, microseconds=rem // 1000
        )
    if isinstance(value, (int, float, np.number)):
        if isinstance(value, (bool, np.bool_)):
            return None
        number = float(value)
        if not math.isfinite(number):
            return None
        return datetime.fromtimestamp(number, tz=timezone.utc)
    text = str(value).strip()
    if not text or text.lower() in ("nan", "nat", "none", "null"):
        return None
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        pass
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y/%m/%d %H:%M:%S",
        "%Y/%m/%d",
        "%d/%m/%Y",
        "%m/%d/%Y",
        "%d %b %Y",
        "%b %d %Y",
    ):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    try:
        number = float(text)
    except ValueError:
        return None
    if math.isfinite(number):
        return datetime.fromtimestamp(number, tz=timezone.utc)
    return None


def epoch_to_wall_clock(value: Any, tz: str | tzinfo | None = None) -> datetime:
    """Convert a UTC epoch float to a datetime in ``tz``."""
    zone = resolve_timezone(tz)
    number = float(value)
    return datetime.fromtimestamp(number, tz=timezone.utc).astimezone(zone)


def wall_clock_to_epoch(value: Any, tz: str | tzinfo | None = None) -> float:
    """Convert a wall-clock value/string to UTC epoch seconds.

    Naive datetimes are interpreted in ``tz``; aware datetimes keep their own
    offset.  Numeric input is already treated as epoch seconds.
    """
    if isinstance(value, (int, float, np.number)) and not isinstance(
        value, (bool, np.bool_)
    ):
        return float(value)
    parsed = parse_datetime_value(value)
    if parsed is None:
        return float("nan")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=resolve_timezone(tz))
    return float(parsed.timestamp())


def _ns_to_wall_datetime(value: Any, tz: tzinfo) -> float:
    """Epoch seconds for one wall-clock datetime64/string value/datetime."""
    if isinstance(value, np.datetime64):
        if np.isnat(value):
            return float("nan")
        ns = int(value.astype("datetime64[ns]").astype(np.int64))
        seconds, rem = divmod(ns, 1_000_000_000)
        naive = datetime(1970, 1, 1) + timedelta(
            seconds=seconds, microseconds=rem // 1000
        )
        return float(naive.replace(tzinfo=tz).timestamp())
    parsed = parse_datetime_value(value)
    if parsed is None:
        return float("nan")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=tz)
    return float(parsed.timestamp())


def _fixed_offset(tz: tzinfo) -> float | None:
    """Return the constant offset of ``tz`` in seconds, or None when DST varies."""
    if isinstance(tz, timezone):
        return float((tz.utcoffset(None) or timedelta(0)).total_seconds())
    try:
        jan = datetime(2024, 1, 15, tzinfo=tz).utcoffset()
        jul = datetime(2024, 7, 15, tzinfo=tz).utcoffset()
    except (OverflowError, ValueError):
        return None
    if jan == jul and jan is not None:
        return float(jan.total_seconds())
    return None


def column_epoch_seconds(col: Any, timezone: str | tzinfo | None = None) -> np.ndarray:
    """Convert a date/date-like column to float UTC epoch seconds (NaT -> NaN)."""
    zone_name = timezone if timezone not in (None, "") else getattr(col, "timezone", "")
    tz = resolve_timezone(zone_name)
    data = col.data if hasattr(col, "data") else np.asarray(col)
    arr = np.asarray(data)

    if arr.dtype.kind == "M":
        ns = arr.astype("datetime64[ns]").astype(np.int64)
        valid = ~np.isnat(arr.astype("datetime64[ns]"))
        naive_seconds = ns.astype(np.float64) / 1e9
        fixed = _fixed_offset(tz)
        if fixed is None:
            result = np.full(naive_seconds.shape, np.nan, dtype=float)
            for index in np.nonzero(valid)[0]:
                result[index] = _ns_to_wall_datetime(
                    arr.astype("datetime64[ns]")[index], tz
                )
            return result
        result = naive_seconds - fixed
        result[~valid] = np.nan
        return result

    if arr.dtype.kind in "fiub":
        # Plain numeric columns already carry epoch seconds (or plain numbers).
        if (
            getattr(col, "col_type", None) is not None
            and str(getattr(col, "col_type", "")) == "Date"
        ):
            return arr.astype(float)
        return arr.astype(float)

    out = np.full(arr.shape, np.nan, dtype=float)
    for index, value in enumerate(arr):
        out[index] = _ns_to_wall_datetime(value, tz)
    return out


def _month_name(month: int, locale: str) -> str:
    key = (locale or "").strip().lower().replace("_", "-")
    if key.startswith("en-gb") or key in ("en", "en-uk"):
        names = _MONTHS["en-gb"]
    elif key.startswith("en"):
        names = _MONTHS["en-us"]
    elif key.startswith("de"):
        names = _MONTHS["de"]
    elif key.startswith("fr"):
        names = _MONTHS["fr"]
    else:
        names = _MONTHS["en-us"]
    return names[month - 1]


#: Common date format tokens offered as defaults in preferences/UI.
DATE_FORMATS = (
    "DD-MM-YYYY",
    "YYYY-MM-DD",
    "MM-DD-YYYY",
    "DD/MM/YYYY",
    "MM/DD/YYYY",
    "DD MMM YYYY",
    "MMM DD, YYYY",
    "MMM dd",
)


def _strftime_pattern(fmt: str) -> str:
    """Translate common UI/date-fns tokens (DD-MM-YYYY, MMM dd) to strftime."""
    if "%" in fmt:
        return fmt
    # Longer tokens first so MMMM/YYYY are not partially consumed by MM/YY.
    tokens = [
        ("YYYY", "%Y"),
        ("yyyy", "%Y"),
        ("MMMM", "%B"),
        ("MMM", "%b"),
        ("YY", "%y"),
        ("yy", "%y"),
        ("MM", "%m"),
        ("DD", "%d"),
        ("dd", "%d"),
        ("HH", "%H"),
        ("mm", "%M"),
        ("ss", "%S"),
    ]
    out = fmt
    for token, directive in tokens:
        out = out.replace(token, directive)
    return out


def format_epoch(
    value: Any,
    *,
    timezone: str | tzinfo | None = None,
    date_format: str = "",
    locale: str = "",
    locator: str = "auto",
) -> str:
    """Format a UTC epoch value as a wall-clock date string in ``timezone``."""
    try:
        epoch = float(value)
    except (TypeError, ValueError):
        return ""
    if not math.isfinite(epoch):
        return ""
    tz = resolve_timezone(timezone)
    dt = epoch_to_wall_clock(epoch, tz)
    return _format_date(dt, date_format, locale, _normalize_locator(locator))


def parse_date_text(
    text: str,
    *,
    timezone: str | tzinfo | None = None,
    date_format: str = "",
) -> float:
    """Parse a wall-clock date string in ``timezone`` into a UTC epoch value.

    Accepts the configured UI token pattern (for example ``DD-MM-YYYY`` or
    ``YYYY-MM-DD``) and common ISO date/datetime strings as a fallback. Raises
    ``ValueError`` with the expected format when the input cannot be parsed.
    """
    raw = str(text or "").strip()
    if not raw:
        raise ValueError("date value is empty")
    tz = resolve_timezone(timezone)
    patterns: list[str] = []
    if date_format:
        patterns.append(_strftime_pattern(date_format))
    patterns.extend(
        (
            "%Y-%m-%d",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%dT%H:%M:%S",
            "%d-%m-%Y",
            "%d/%m/%Y",
            "%Y/%m/%d",
            "%m/%d/%Y",
            "%d %b %Y",
            "%b %d, %Y",
        )
    )
    # Explicit ISO strings carrying an offset keep their own timezone.
    with_offset = raw.replace("Z", "+00:00")
    if "T" in with_offset or " " in with_offset:
        try:
            parsed = datetime.fromisoformat(with_offset)
        except ValueError:
            parsed = None
        if parsed is not None and parsed.tzinfo is not None:
            return float(parsed.timestamp())
    for pattern in patterns:
        try:
            parsed = datetime.strptime(raw, pattern)
        except ValueError:
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=tz)
        return float(parsed.timestamp())
    expected = date_format or "YYYY-MM-DD"
    raise ValueError(f"invalid date {raw!r}; expected format {expected}")


def _format_date(dt: datetime, fmt: str, locale: str, locator: str) -> str:
    if fmt:
        text = dt.strftime(_strftime_pattern(fmt))
        return text.replace(dt.strftime("%b"), _month_name(dt.month, locale)).replace(
            dt.strftime("%B"), _month_name(dt.month, locale)
        )
    key = (locale or "").strip().lower().replace("_", "-")
    if locator == "months":
        return f"{_month_name(dt.month, key)} {dt.year}"
    if key.startswith("en-gb") or key in ("en", "en-uk"):
        return f"{dt.day:02d} {_month_name(dt.month, key)}"
    if key.startswith("en"):
        return f"{_month_name(dt.month, key)} {dt.day}"
    return dt.strftime("%Y-%m-%d")


def _day_start_epoch(day: date, tz: tzinfo) -> float:
    return float(datetime(day.year, day.month, day.day, tzinfo=tz).timestamp())


def _missing_report(
    present_days: set[date], first: date, last: date
) -> tuple[list[str], int, list[list[float]], list[date]]:
    total_days = (last - first).days + 1
    if total_days <= 0 or total_days > 4000:
        return [], 0, [], []
    missing: list[date] = []
    cursor = first
    one = timedelta(days=1)
    while cursor <= last:
        if cursor not in present_days:
            missing.append(cursor)
        cursor += one
    if not missing:
        return [], 0, [], []
    ranges: list[str] = []
    gaps: list[list[float]] = []
    run: list[date] = [missing[0]]
    for day in missing[1:]:
        if day - run[-1] == one:
            run.append(day)
        else:
            ranges.append(
                run[0].isoformat()
                if len(run) == 1
                else f"{run[0].isoformat()}..{run[-1].isoformat()}"
            )
            run = [day]
    ranges.append(
        run[0].isoformat()
        if len(run) == 1
        else f"{run[0].isoformat()}..{run[-1].isoformat()}"
    )
    # Build gap intervals over the missing date blocks.
    block: list[date] = [missing[0]]
    for day in missing[1:]:
        if day - block[-1] == one:
            block.append(day)
        else:
            gaps.append([block[0].toordinal(), block[-1].toordinal()])
            block = [day]
    gaps.append([block[0].toordinal(), block[-1].toordinal()])
    return ranges, len(missing), gaps, missing


def _human_gap(missing: list[date]) -> str:
    first = missing[0]
    last = missing[-1]
    if len(missing) == 1:
        return f"{_MONTHS['en-us'][first.month - 1]} {first.day}"
    if first.month == last.month:
        return f"{_MONTHS['en-us'][first.month - 1]} {first.day}–{last.day}"
    return (
        f"{_MONTHS['en-us'][first.month - 1]} {first.day}–"
        f"{_MONTHS['en-us'][last.month - 1]} {last.day}"
    )


def _normalize_locator(locator: str) -> str:
    text = str(locator or "auto").strip().lower()
    aliases = {
        "day": "days",
        "daily": "days",
        "week": "weeks",
        "weekly": "weeks",
        "month": "months",
        "monthly": "months",
    }
    text = aliases.get(text, text)
    return text if text in DATE_TICK_LOCATORS else "auto"


def axis_ticks(
    epochs: Any,
    *,
    timezone: str | tzinfo | None = None,
    locale: str = "",
    date_format: str = "",
    locator: str = "auto",
    max_ticks: int = 8,
) -> dict[str, Any]:
    """Tick positions/labels and missing-date report for an epoch axis."""
    tz = resolve_timezone(timezone)
    tz_text = (
        timezone
        if isinstance(timezone, str) and timezone.strip()
        else str(getattr(tz, "key", "") or "UTC")
    )
    values = np.asarray(epochs, dtype=float).reshape(-1)
    finite = values[np.isfinite(values)]
    base: dict[str, Any] = {
        "positions": [],
        "labels": [],
        "missing_dates": [],
        "missing_count": 0,
        "timezone": tz_text,
        "timezone_label": timezone_label(tz),
        "format": date_format or "",
        "locale": locale or "",
        "locator": _normalize_locator(locator),
        "epoch_range": [0.0, 0.0],
        "note": "",
        "gaps": [],
    }
    if finite.size == 0:
        base["note"] = "No dates"
        return base

    lo = float(np.min(finite))
    hi = float(np.max(finite))
    start = epoch_to_wall_clock(lo, tz)
    end = epoch_to_wall_clock(hi, tz)
    span_days = max(0.0, (hi - lo) / 86400.0)
    loc = _normalize_locator(locator)
    if loc == "auto":
        if span_days <= 14.0:
            loc = "days"
        elif span_days <= 120.0:
            loc = "weeks"
        else:
            loc = "months"

    ticks: list[datetime] = []
    if loc == "days":
        day = start.date()
        last_day = end.date()
        count = (last_day - day).days + 1
        step = max(1, math.ceil(count / max(1, int(max_ticks))))
        index = 0
        cursor = day
        while cursor <= last_day:
            if index % step == 0:
                ticks.append(datetime(cursor.year, cursor.month, cursor.day))
            cursor += timedelta(days=1)
            index += 1
    elif loc == "weeks":
        day = start.date()
        # Advance to the first Monday on/after the start date.
        offset = (7 - day.weekday()) % 7
        cursor = day + timedelta(days=offset)
        last_day = end.date()
        if cursor > last_day:
            cursor = day
        all_weeks: list[date] = []
        while cursor <= last_day:
            all_weeks.append(cursor)
            cursor += timedelta(days=7)
        step = max(1, math.ceil(len(all_weeks) / max(1, int(max_ticks))))
        ticks = [
            datetime(week.year, week.month, week.day) for week in all_weeks[::step]
        ]
    else:  # months
        year, month = start.year, start.month
        months: list[tuple[int, int]] = []
        while (year, month) <= (end.year, end.month):
            months.append((year, month))
            month += 1
            if month > 12:
                month = 1
                year += 1
        step = max(1, math.ceil(len(months) / max(1, int(max_ticks))))
        ticks = [datetime(y, m, 1) for y, m in months[::step]]

    if not ticks:
        ticks = [start.replace(tzinfo=None), end.replace(tzinfo=None)]

    positions = [float(tick.replace(tzinfo=tz).timestamp()) for tick in ticks]
    labels = [_format_date(tick, date_format, locale, loc) for tick in ticks]

    present = {epoch_to_wall_clock(value, tz).date() for value in finite}
    missing_ranges, missing_count, gap_ordinals, missing_days = _missing_report(
        present, start.date(), end.date()
    )
    gaps = [
        [
            _day_start_epoch(date.fromordinal(a), tz),
            _day_start_epoch(date.fromordinal(b) + timedelta(days=1), tz),
        ]
        for a, b in gap_ordinals
    ]
    note = ""
    if missing_days:
        # Group consecutive missing days for the human note.
        blocks: list[list[date]] = [[missing_days[0]]]
        for day in missing_days[1:]:
            if day - blocks[-1][-1] == timedelta(days=1):
                blocks[-1].append(day)
            else:
                blocks.append([day])
        note = "; ".join(
            f"{_human_gap(block)} missing · skipped" for block in blocks[:3]
        )
        if len(blocks) > 3:
            note += f" (+{len(blocks) - 3} more)"
        note += f" ({missing_count})"

    base.update(
        {
            "positions": positions,
            "labels": labels,
            "missing_dates": missing_ranges,
            "missing_count": int(missing_count),
            "locator": loc,
            "epoch_range": [lo, hi],
            "note": note,
            "gaps": gaps,
        }
    )
    return base


def date_range_selection(
    project: Any,
    source: str,
    x_column: str,
    y_column: str,
    start_text: Any,
    end_text: Any,
    tz_name: str | tzinfo | None,
):
    """Map wall-clock date bounds to epochs and select the matching rows."""
    from . import selection

    tz = resolve_timezone(tz_name)
    start = wall_clock_to_epoch(start_text, tz)
    end = wall_clock_to_epoch(end_text, tz)
    if not math.isfinite(start) or not math.isfinite(end):
        raise ValueError("start and end must be valid dates")
    if start > end:
        start, end = end, start
    sheet = project.sheet(source)
    if sheet is None:
        raise KeyError(f"no worksheet {source!r}")
    xcol = sheet.column(x_column)
    ycol = sheet.column(y_column)
    if xcol is None:
        raise KeyError(f"no column {x_column!r} in {source!r}")
    if ycol is None:
        raise KeyError(f"no column {y_column!r} in {source!r}")
    epochs = column_epoch_seconds(xcol, tz)
    return selection._build_x_selection(
        project,
        sheet,
        x_column,
        y_column,
        epochs,
        start,
        end,
    )


__all__ = [
    "DATE_FORMATS",
    "DATE_TICK_LOCATORS",
    "MISSING_DATE_POLICIES",
    "axis_ticks",
    "column_epoch_seconds",
    "date_range_selection",
    "epoch_to_wall_clock",
    "format_epoch",
    "parse_date_text",
    "parse_datetime_value",
    "resolve_timezone",
    "timezone_label",
    "wall_clock_to_epoch",
]
