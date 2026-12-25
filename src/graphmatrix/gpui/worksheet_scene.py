"""Headless worksheet state and virtualized GPUI ``Scene2D`` builder.

The model and reducer here are pure Python so worksheet selection, navigation,
editing and geometry stay testable without GPU tooling.  Rendering happens in
:func:`build_scene`, which imports ``gpui_toolkit`` lazily and only emits nodes
for the visible row/column window.
"""

from __future__ import annotations

import importlib
import math
import numbers
import weakref
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from graphmatrix.core.model import Column, Worksheet
from graphmatrix.core.plot_themes import resolve_theme

from .design import DARK, LIGHT

DEFAULT_VIEWPORT_WIDTH = 800.0
DEFAULT_VIEWPORT_HEIGHT = 600.0
MIN_SCENE_DIMENSION = 1.0
MAX_SCENE_DIMENSION = 1_000_000.0
DEFAULT_ROW_HEIGHT = 28.0
DEFAULT_COL_WIDTH = 96.0
DEFAULT_MIN_COL_WIDTH = 40.0
DEFAULT_MAX_COL_WIDTH = 260.0
DEFAULT_HEADER_HEIGHT = 28.0
DEFAULT_ROW_HEADER_WIDTH = 48.0
DEFAULT_CELL_PADDING = 6.0
DEFAULT_FONT_SIZE = 12.0
TEXT_WIDTH_FACTOR = 0.62
MAX_AUTO_SAMPLE_ROWS = 32
MAX_TEXT_CHARS = 256

_IMPLICIT_REVISIONS: weakref.WeakKeyDictionary[Worksheet, dict[str, int]] = (
    weakref.WeakKeyDictionary()
)

_KEY_ALIASES = {
    "arrowup": "up",
    "up": "up",
    "arrowdown": "down",
    "down": "down",
    "arrowleft": "left",
    "left": "left",
    "arrowright": "right",
    "right": "right",
    "return": "enter",
    "enter": "enter",
    "esc": "escape",
    "escape": "escape",
    "pgup": "pageup",
    "page_up": "pageup",
    "pageup": "pageup",
    "pgdn": "pagedown",
    "page_down": "pagedown",
    "pagedown": "pagedown",
    "del": "delete",
    "delete": "delete",
    "backspace": "backspace",
    "tab": "tab",
    "home": "home",
    "end": "end",
    "f2": "f2",
}


def _finite(value: Any, fallback: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fallback
    return number if math.isfinite(number) else fallback


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(value, high))


def _scene_dimension(value: Any, fallback: float, name: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a positive finite number") from exc
    if not math.isfinite(number):
        raise ValueError(f"{name} must be a positive finite number")
    return _clamp(number, MIN_SCENE_DIMENSION, MAX_SCENE_DIMENSION)


def _single_line(text: str) -> str:
    result = str(text).replace("\r\n", " ")
    for token in ("\r", "\n", "\t", "\u2028", "\u2029"):
        result = result.replace(token, " ")
    return result


def _truncate_text(text: str, limit: int = MAX_TEXT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)] + "\u2026"


def format_value(value: Any, *, decimal: int | None = None) -> str:
    """Format a worksheet cell value as a single display line."""
    if value is None:
        return ""
    if isinstance(value, (bool, np.bool_)):
        return "True" if bool(value) else "False"
    if isinstance(value, np.datetime64):
        return "" if np.isnat(value) else str(value)
    if isinstance(value, numbers.Integral):
        return str(int(value))
    if isinstance(value, numbers.Real):
        number = float(value)
        if math.isnan(number):
            return ""
        if decimal is not None:
            return f"{number:.{max(0, int(decimal))}f}"
        return f"{number:g}"
    return _single_line(str(value))


def _coerce_number(column: Column, value: Any) -> float:
    if value is None:
        return math.nan
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return math.nan
        try:
            return float(text)
        except ValueError as exc:
            raise ValueError(
                f"{value!r} is not a number for column {column.name!r}"
            ) from exc
    if isinstance(value, (bool, np.bool_)):
        return float(bool(value))
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"{value!r} is not a number for column {column.name!r}"
        ) from exc


def _column_kind(column: Column) -> str:
    if column.col_type.is_numeric:
        return "numeric"
    if column.dtype.kind == "M":
        return "datetime"
    return "text"


def _coerce_value(column: Column, value: Any) -> Any:
    kind = _column_kind(column)
    if kind == "numeric":
        return _coerce_number(column, value)
    if kind == "datetime":
        if value is None:
            return np.datetime64("NaT")
        text = str(value).strip()
        if not text:
            return np.datetime64("NaT")
        try:
            return np.datetime64(text)
        except ValueError as exc:
            raise ValueError(
                f"{value!r} is not a date for column {column.name!r}"
            ) from exc
    return "" if value is None else str(value)


def _rebuild_column(column: Column, values: Sequence[Any], dtype: Any) -> None:
    column.delete_rows(0, len(column))
    column.data = np.asarray(list(values), dtype=dtype)


def _promote_numeric_column(column: Column) -> None:
    """Promote integer/string numeric storage to float via public methods."""
    kind = column.dtype.kind
    if kind in "iub":
        column.insert_blanks(len(column), 1)
        column.delete_rows(len(column) - 1, 1)
    elif kind in "USM":
        try:
            converted = [_coerce_number(column, value) for value in column.values]
        except ValueError:
            converted = [math.nan] * len(column)
        _rebuild_column(column, converted, np.float64)


def _promote_text_column(column: Column) -> None:
    """Promote fixed-width or numeric storage on a text column to object."""
    kind = column.dtype.kind
    if kind == "O":
        return
    if kind in "US":
        column.insert_blanks(len(column), 1)
        column.delete_rows(len(column) - 1, 1)
        return
    converted = [format_value(value) for value in column.values]
    _rebuild_column(column, converted, object)


@dataclass(frozen=True)
class WorksheetTheme:
    """Colours used by the worksheet ``Scene2D`` renderer."""

    bg: str = "#ffffff"
    header_bg: str = LIGHT["bg.chrome"]
    grid: str = LIGHT["border.subtle"]
    text: str = LIGHT["text.primary"]
    selected: str = LIGHT["accent.soft"]
    accent: str = LIGHT["accent.photon"]


def _parse_rgb(color: str) -> tuple[int, int, int]:
    text = str(color or "").strip().lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    if len(text) < 6:
        return (0, 0, 0)
    try:
        return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)
    except ValueError:
        return (0, 0, 0)


def _hex_rgb(rgb: tuple[int, int, int]) -> str:
    red = max(0, min(255, round(rgb[0])))
    green = max(0, min(255, round(rgb[1])))
    blue = max(0, min(255, round(rgb[2])))
    return f"#{red:02x}{green:02x}{blue:02x}"


def _blend(top: str, bottom: str, alpha: float) -> str:
    tr, tg, tb = _parse_rgb(top)
    br, bg, bb = _parse_rgb(bottom)
    ratio = max(0.0, min(1.0, float(alpha)))
    return _hex_rgb(
        (
            br + (tr - br) * ratio,
            bg + (tg - bg) * ratio,
            bb + (tb - bb) * ratio,
        )
    )


def _luminance(color: str) -> float:
    r, g, b = _parse_rgb(color)
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0


def worksheet_theme_for(app_theme: str = "classic-dark") -> WorksheetTheme:
    """Derive a styled worksheet palette from the active canvas theme.

    The sheet background follows the canvas theme contract, while headers,
    grid lines, text and photon selection chrome use the design tokens.
    """
    bg, _fg, _grid_alpha = resolve_theme("", app_theme)
    tokens = LIGHT if _luminance(bg) >= 0.5 else DARK
    return WorksheetTheme(
        bg=bg,
        header_bg=tokens["bg.chrome"],
        grid=tokens["border.subtle"],
        text=tokens["text.primary"],
        selected=tokens["accent.soft"],
        accent=tokens["accent.photon"],
    )


@dataclass(init=False)
class WorksheetScene:
    """Viewport, selection, column widths and edit helpers for a ``Worksheet``.

    ``scroll_row`` and ``scroll_col`` are top-left visible row/column indices.
    ``selected_cell``, ``selected_column`` and ``selected_row`` are mutually
    exclusive; ``cursor_row``/``cursor_col`` retain keyboard navigation state.
    """

    worksheet: Worksheet
    viewport_width: float = DEFAULT_VIEWPORT_WIDTH
    viewport_height: float = DEFAULT_VIEWPORT_HEIGHT
    scroll_row: int = 0
    scroll_col: int = 0
    row_height: float = DEFAULT_ROW_HEIGHT
    default_col_width: float = DEFAULT_COL_WIDTH
    min_col_width: float = DEFAULT_MIN_COL_WIDTH
    max_col_width: float = DEFAULT_MAX_COL_WIDTH
    header_height: float = DEFAULT_HEADER_HEIGHT
    row_header_width: float = DEFAULT_ROW_HEADER_WIDTH
    cell_padding: float = DEFAULT_CELL_PADDING
    font_size: float = DEFAULT_FONT_SIZE
    theme: WorksheetTheme = field(default_factory=WorksheetTheme)
    col_widths: dict[int, float] = field(default_factory=dict)
    selected_cell: tuple[int, int] | None = None
    selected_column: int | None = None
    selected_row: int | None = None
    range_anchor: tuple[int, int] | None = None
    range_end: tuple[int, int] | None = None
    cursor_row: int = 0
    cursor_col: int = 0
    revision: int = 0
    scene_id: str = "worksheet-scene"
    auto_width_sample_rows: int = MAX_AUTO_SAMPLE_ROWS

    def __init__(
        self,
        worksheet: Worksheet,
        viewport_width: float = DEFAULT_VIEWPORT_WIDTH,
        viewport_height: float = DEFAULT_VIEWPORT_HEIGHT,
        *,
        width: float | None = None,
        height: float | None = None,
        scroll_row: int = 0,
        scroll_col: int = 0,
        row_height: float = DEFAULT_ROW_HEIGHT,
        default_col_width: float = DEFAULT_COL_WIDTH,
        min_col_width: float = DEFAULT_MIN_COL_WIDTH,
        max_col_width: float = DEFAULT_MAX_COL_WIDTH,
        header_height: float = DEFAULT_HEADER_HEIGHT,
        row_header_width: float = DEFAULT_ROW_HEADER_WIDTH,
        cell_padding: float = DEFAULT_CELL_PADDING,
        font_size: float = DEFAULT_FONT_SIZE,
        theme: WorksheetTheme | None = None,
        col_widths: dict[int, float] | None = None,
        selected_cell: tuple[int, int] | None = None,
        selected_column: int | None = None,
        selected_row: int | None = None,
        range_anchor: tuple[int, int] | None = None,
        range_end: tuple[int, int] | None = None,
        cursor_row: int = 0,
        cursor_col: int = 0,
        revision: int = 0,
        scene_id: str = "worksheet-scene",
        auto_width_sample_rows: int = MAX_AUTO_SAMPLE_ROWS,
    ) -> None:
        self.worksheet = worksheet
        self.viewport_width = viewport_width if width is None else width
        self.viewport_height = viewport_height if height is None else height
        self.scroll_row = scroll_row
        self.scroll_col = scroll_col
        self.row_height = row_height
        self.default_col_width = default_col_width
        self.min_col_width = min_col_width
        self.max_col_width = max_col_width
        self.header_height = header_height
        self.row_header_width = row_header_width
        self.cell_padding = cell_padding
        self.font_size = font_size
        self.theme = WorksheetTheme() if theme is None else theme
        self.col_widths = {} if col_widths is None else dict(col_widths)
        self.selected_cell = selected_cell
        self.selected_column = selected_column
        self.selected_row = selected_row
        self.range_anchor = range_anchor
        self.range_end = range_end
        self.cursor_row = cursor_row
        self.cursor_col = cursor_col
        self.revision = revision
        self.scene_id = scene_id
        self.auto_width_sample_rows = auto_width_sample_rows
        self.__post_init__()

    def __post_init__(self) -> None:
        self.viewport_width = _clamp(
            _finite(self.viewport_width, DEFAULT_VIEWPORT_WIDTH),
            MIN_SCENE_DIMENSION,
            MAX_SCENE_DIMENSION,
        )
        self.viewport_height = _clamp(
            _finite(self.viewport_height, DEFAULT_VIEWPORT_HEIGHT),
            MIN_SCENE_DIMENSION,
            MAX_SCENE_DIMENSION,
        )
        self.row_height = max(1.0, _finite(self.row_height, DEFAULT_ROW_HEIGHT))
        self.min_col_width = max(
            1.0, _finite(self.min_col_width, DEFAULT_MIN_COL_WIDTH)
        )
        self.max_col_width = max(
            self.min_col_width, _finite(self.max_col_width, DEFAULT_MAX_COL_WIDTH)
        )
        self.default_col_width = _clamp(
            _finite(self.default_col_width, DEFAULT_COL_WIDTH),
            self.min_col_width,
            self.max_col_width,
        )
        self.header_height = max(
            0.0, _finite(self.header_height, DEFAULT_HEADER_HEIGHT)
        )
        self.row_header_width = max(
            0.0, _finite(self.row_header_width, DEFAULT_ROW_HEADER_WIDTH)
        )
        self.cell_padding = max(0.0, _finite(self.cell_padding, DEFAULT_CELL_PADDING))
        self.font_size = max(1.0, _finite(self.font_size, DEFAULT_FONT_SIZE))
        self.scroll_row = max(0, int(self.scroll_row))
        self.scroll_col = max(0, int(self.scroll_col))
        self.cursor_row = max(0, int(self.cursor_row))
        self.cursor_col = max(0, int(self.cursor_col))
        self.revision = max(0, int(self.revision))
        self.auto_width_sample_rows = max(0, int(self.auto_width_sample_rows))

        had_selection = any(
            value is not None
            for value in (self.selected_cell, self.selected_column, self.selected_row)
        )
        if self.selected_cell is not None:
            cell = self._clamp_cell(*self.selected_cell)
            self.selected_cell = cell
            self.selected_column = None
            self.selected_row = None
            if self.range_anchor is not None and self.range_end is not None:
                anchor = self._clamp_cell(*self.range_anchor)
                end = self._clamp_cell(*self.range_end)
                if anchor is None or end is None:
                    self.range_anchor = self.range_end = None
                elif anchor == end:
                    self.range_anchor = self.range_end = None
                    self.selected_cell = anchor
                else:
                    self.range_anchor = anchor
                    self.range_end = end
                    self.selected_cell = end
        elif self.selected_column is not None:
            col = int(self.selected_column)
            self.selected_column = (
                _clamp_index(col, self.num_columns) if self.num_columns else None
            )
            self.selected_row = None
            self.range_anchor = None
            self.range_end = None
        elif self.selected_row is not None:
            row = int(self.selected_row)
            self.selected_row = (
                _clamp_index(row, self.num_rows) if self.num_rows else None
            )
            self.range_anchor = None
            self.range_end = None
        else:
            self.range_anchor = None
            self.range_end = None
        if not had_selection and self.num_rows > 0 and self.num_columns > 0:
            self.selected_cell = (0, 0)

        if self.selected_cell is not None:
            self.cursor_row, self.cursor_col = self.selected_cell
        elif self.selected_column is not None:
            self.cursor_col = self.selected_column
        elif self.selected_row is not None:
            self.cursor_row = self.selected_row
        self.cursor_row = (
            _clamp_index(self.cursor_row, self.num_rows) if self.num_rows else 0
        )
        self.cursor_col = (
            _clamp_index(self.cursor_col, self.num_columns) if self.num_columns else 0
        )

        for col in range(self.num_columns):
            if col not in self.col_widths:
                self.col_widths[col] = self.auto_col_width(col)

    # -- derived dimensions ---------------------------------------------------
    @property
    def sheet(self) -> Worksheet:
        """Alias for the wrapped :attr:`worksheet`."""
        return self.worksheet

    @property
    def num_rows(self) -> int:
        return self.worksheet.num_rows

    @property
    def num_columns(self) -> int:
        return self.worksheet.num_columns

    @property
    def num_cols(self) -> int:
        return self.worksheet.num_columns

    @property
    def width(self) -> float:
        return self.viewport_width

    @width.setter
    def width(self, value: float) -> None:
        self.viewport_width = _clamp(
            _finite(value, DEFAULT_VIEWPORT_WIDTH),
            MIN_SCENE_DIMENSION,
            MAX_SCENE_DIMENSION,
        )

    @property
    def height(self) -> float:
        return self.viewport_height

    @height.setter
    def height(self, value: float) -> None:
        self.viewport_height = _clamp(
            _finite(value, DEFAULT_VIEWPORT_HEIGHT),
            MIN_SCENE_DIMENSION,
            MAX_SCENE_DIMENSION,
        )

    @property
    def content_width(self) -> float:
        return max(0.0, self.viewport_width - self.row_header_width)

    @property
    def content_height(self) -> float:
        return max(0.0, self.viewport_height - self.header_height)

    # -- headers and column widths -------------------------------------------
    def header_text(self, col: int) -> str:
        """Single-line column header label, including the column type."""
        if not 0 <= col < self.num_columns:
            return ""
        column = self.worksheet.columns[col]
        name = _single_line(column.name).strip()
        type_label = _single_line(column.col_type.value).strip()
        if not name:
            return type_label
        if not type_label or name == type_label:
            return name
        return f"{name} ({type_label})"

    def auto_col_width(self, col: int) -> float:
        """Estimate a sensible width from the header and sampled cell text."""
        if not 0 <= col < self.num_columns:
            return self.default_col_width
        column = self.worksheet.columns[col]
        longest = len(self.header_text(col))
        sample_count = min(len(column), self.auto_width_sample_rows)
        for row in range(sample_count):
            text = self.display_text(row, col)
            if text:
                longest = max(longest, len(text))
        if longest <= 0:
            return self.default_col_width
        width = (
            longest * self.font_size * TEXT_WIDTH_FACTOR + 2.0 * self.cell_padding + 2.0
        )
        return _clamp(width, self.min_col_width, self.max_col_width)

    def refresh_col_widths(self) -> None:
        """Recompute all column widths from current headers and sample data."""
        self.col_widths = {
            col: self.auto_col_width(col) for col in range(self.num_columns)
        }

    def col_width(self, col: int) -> float:
        """Width of column ``col`` in pixels, using overrides when present."""
        if not 0 <= col < self.num_columns:
            return self.default_col_width
        override = self.col_widths.get(col)
        if override is not None:
            value = _finite(override, 0.0)
            if value > 0:
                return max(1.0, value)
        return self.auto_col_width(col)

    def column_width(self, col: int) -> float:
        """Alias for :meth:`col_width`."""
        return self.col_width(col)

    def set_col_width(self, col: int, width: float) -> float:
        """Set and return a clamped manual column width."""
        if not 0 <= col < self.num_columns:
            raise IndexError(f"column {col} out of range")
        value = _finite(width, self.default_col_width)
        clamped = _clamp(value, self.min_col_width, self.max_col_width)
        self.col_widths[col] = clamped
        return clamped

    # -- cell values ----------------------------------------------------------
    def cell_value(self, row: int, col: int) -> Any:
        """Raw stored value, or ``None`` outside the populated sheet."""
        if col < 0 or col >= self.num_columns or row < 0:
            return None
        column = self.worksheet.columns[col]
        if row >= len(column):
            return None
        return column.get(row)

    def display_text(self, row: int, col: int) -> str:
        """Single-line display text for a cell (``""`` for blanks)."""
        if not 0 <= col < self.num_columns or row < 0:
            return ""
        column = self.worksheet.columns[col]
        if row >= len(column):
            return ""
        mask = column.mask
        if mask is not None and row < len(mask) and bool(mask[row]):
            return ""
        value = column.get(row)
        return _single_line(format_value(value, decimal=column.decimal))

    def coerce_value(self, col: int, value: Any) -> Any:
        """Coerce ``value`` for column ``col`` using :meth:`set_value` rules.

        Numeric columns parse numbers/blanks to floats, datetime columns to
        ``np.datetime64`` (blank -> ``NaT``), and text columns to strings.
        """
        if not 0 <= col < self.num_columns:
            raise IndexError(
                f"column {col} out of range for worksheet {self.worksheet.name!r}"
            )
        return _coerce_value(self.worksheet.columns[col], value)

    def prepare_column_for_write(self, col: int) -> None:
        """Promote column ``col``'s storage when a typed write needs it.

        Integer numeric columns are promoted to floats so blanks/NaNs are
        representable, and fixed-width/string text columns to object storage
        so edits are never truncated.
        """
        if not 0 <= col < self.num_columns:
            raise IndexError(
                f"column {col} out of range for worksheet {self.worksheet.name!r}"
            )
        column = self.worksheet.columns[col]
        if _column_kind(column) == "numeric":
            _promote_numeric_column(column)
        elif _column_kind(column) == "text":
            _promote_text_column(column)

    def set_value(self, row: int, col: int, value: Any) -> None:
        """Write a typed value through ``Worksheet``/``Column``.

        Numeric columns store floats (blank text becomes ``NaN``), text columns
        store strings, and integer/fixed-width columns are promoted so values
        are not silently truncated or rejected.
        """
        if not 0 <= col < self.num_columns:
            raise IndexError(
                f"column {col} out of range for worksheet {self.worksheet.name!r}"
            )
        row = int(row)
        if row < 0:
            raise IndexError("row must be non-negative")
        parsed = self.coerce_value(col, value)
        self.prepare_column_for_write(col)
        self.worksheet.set_value(row, col, parsed)

    # -- scrolling and virtualization ----------------------------------------
    def clamp_scroll(self) -> None:
        """Clamp scroll indices to the populated range."""
        rows, cols = self.num_rows, self.num_columns
        self.scroll_row = _clamp_index(self.scroll_row, rows) if rows else 0
        self.scroll_col = _clamp_index(self.scroll_col, cols) if cols else 0

    def _normalized_scroll_row(self) -> int:
        rows = self.num_rows
        if rows <= 0:
            return 0
        return _clamp_index(self.scroll_row, rows)

    def _normalized_scroll_col(self) -> int:
        cols = self.num_columns
        if cols <= 0:
            return 0
        return _clamp_index(self.scroll_col, cols)

    def visible_row_range(self) -> range:
        """Half-open range of rows currently inside the viewport."""
        self.clamp_scroll()
        rows = self.num_rows
        if rows <= 0:
            return range(0)
        avail = self.content_height
        if avail <= 0:
            return range(self.scroll_row, self.scroll_row)
        capacity = max(1, math.ceil(avail / self.row_height - 1e-9))
        end = min(rows, self.scroll_row + capacity)
        return range(self.scroll_row, end)

    def visible_col_range(self) -> range:
        """Half-open range of columns intersecting the viewport."""
        self.clamp_scroll()
        cols = self.num_columns
        if cols <= 0:
            return range(0)
        avail = self.content_width
        if avail <= 0:
            return range(self.scroll_col, self.scroll_col)
        used = 0.0
        end = self.scroll_col
        while end < cols:
            used += self.col_width(end)
            end += 1
            if used >= avail - 1e-9:
                break
        return range(self.scroll_col, end)

    def visible_rows(self) -> range:
        """Alias for :meth:`visible_row_range`."""
        return self.visible_row_range()

    def visible_cols(self) -> range:
        """Alias for :meth:`visible_col_range`."""
        return self.visible_col_range()

    def _ensure_row_visible(self, row: int) -> None:
        rows = self.num_rows
        if rows <= 0:
            return
        target = _clamp_index(row, rows)
        self.clamp_scroll()
        avail = self.content_height
        if avail <= 0:
            self.scroll_row = target
        else:
            visible_count = max(1, int(avail // self.row_height))
            if target < self.scroll_row:
                self.scroll_row = target
            elif target >= self.scroll_row + visible_count:
                self.scroll_row = target - visible_count + 1
        self.clamp_scroll()

    def _ensure_col_visible(self, col: int) -> None:
        cols = self.num_columns
        if cols <= 0:
            return
        target = _clamp_index(col, cols)
        self.clamp_scroll()
        avail = self.content_width
        if avail <= 0 or target < self.scroll_col:
            self.scroll_col = target
        else:
            while self.scroll_col < target:
                total = sum(
                    self.col_width(index)
                    for index in range(self.scroll_col, target + 1)
                )
                if total <= avail + 1e-9:
                    break
                self.scroll_col += 1
        self.clamp_scroll()

    def ensure_visible(self, row: int, col: int) -> None:
        """Scroll minimally so ``(row, col)`` is fully visible."""
        self._ensure_row_visible(row)
        self._ensure_col_visible(col)

    # -- geometry and hit testing --------------------------------------------
    def column_x(self, col: int) -> float:
        """Scene x coordinate of column ``col``'s left edge."""
        start = self._normalized_scroll_col()
        col = int(col)
        if col >= start:
            offset = sum(self.col_width(index) for index in range(start, col))
        else:
            offset = -sum(self.col_width(index) for index in range(col, start))
        return self.row_header_width + offset

    def row_y(self, row: int) -> float:
        """Scene y coordinate of row ``row``'s top edge."""
        start = self._normalized_scroll_row()
        return self.header_height + (int(row) - start) * self.row_height

    def cell_rect(self, row: int, col: int) -> tuple[float, float, float, float]:
        """Bounding box ``(x, y, width, height)`` for a cell in scene space."""
        if not 0 <= row < self.num_rows:
            raise IndexError(f"row {row} out of range")
        if not 0 <= col < self.num_columns:
            raise IndexError(f"column {col} out of range")
        return (
            self.column_x(col),
            self.row_y(row),
            self.col_width(col),
            self.row_height,
        )

    def cell_bounds(self, row: int, col: int) -> tuple[float, float, float, float]:
        """Alias for :meth:`cell_rect`."""
        return self.cell_rect(row, col)

    def content_rect(self) -> tuple[float, float, float, float]:
        """Visible data area excluding the frozen headers."""
        return (
            self.row_header_width,
            self.header_height,
            self.content_width,
            self.content_height,
        )

    def selected_cell_rect(self) -> tuple[float, float, float, float] | None:
        """Bounding box of the selected cell, if one is selected."""
        cell = self._valid_selected_cell()
        if cell is None:
            return None
        return self.cell_rect(*cell)

    def selected_range(self) -> tuple[int, int, int, int] | None:
        """Selected cell block as ``(row0, col0, row1, col1)`` inclusive."""
        if self.num_rows <= 0 or self.num_columns <= 0:
            return None
        if self.range_anchor is not None and self.range_end is not None:
            a = self._clamp_cell(*self.range_anchor)
            b = self._clamp_cell(*self.range_end)
            if a is not None and b is not None:
                return (
                    min(a[0], b[0]),
                    min(a[1], b[1]),
                    max(a[0], b[0]),
                    max(a[1], b[1]),
                )
        cell = self._valid_selected_cell()
        if cell is not None:
            return (cell[0], cell[1], cell[0], cell[1])
        if (
            self.selected_column is not None
            and 0 <= int(self.selected_column) < self.num_columns
        ):
            col = int(self.selected_column)
            return (0, col, self.num_rows - 1, col)
        if (
            self.selected_row is not None
            and 0 <= int(self.selected_row) < self.num_rows
        ):
            row = int(self.selected_row)
            return (row, 0, row, self.num_columns - 1)
        return None

    def selection_bounds(self) -> tuple[float, float, float, float] | None:
        """Bounding box of the active cell, range, column or row selection."""
        cell = self._valid_selected_cell()
        if cell is not None:
            selected = self.selected_range()
            if selected is not None:
                r0, c0, r1, c1 = selected
                if (r0, c0, r1, c1) != (cell[0], cell[1], cell[0], cell[1]):
                    x0 = self.column_x(c0)
                    y0 = self.row_y(r0)
                    x1 = self.column_x(c1) + self.col_width(c1)
                    y1 = self.row_y(r1) + self.row_height
                    return (x0, y0, max(0.0, x1 - x0), max(0.0, y1 - y0))
            return self.cell_rect(*cell)
        if (
            self.selected_column is not None
            and 0 <= int(self.selected_column) < self.num_columns
        ):
            col = int(self.selected_column)
            return (
                self.column_x(col),
                self.header_height,
                self.col_width(col),
                self.content_height,
            )
        if (
            self.selected_row is not None
            and 0 <= int(self.selected_row) < self.num_rows
        ):
            row = int(self.selected_row)
            return (
                self.row_header_width,
                self.row_y(row),
                self.content_width,
                self.row_height,
            )
        return None

    def _col_at_x(self, x: float) -> int | None:
        for col in self.visible_col_range():
            start = self.column_x(col)
            if start <= x < start + self.col_width(col):
                return col
        return None

    def _row_at_y(self, y: float) -> int | None:
        if self.num_rows <= 0:
            return None
        if y < self.header_height or y >= self.viewport_height:
            return None
        row = self._normalized_scroll_row() + math.floor(
            (y - self.header_height) / self.row_height
        )
        if 0 <= row < self.num_rows:
            return row
        return None

    def hit_test(self, x: float, y: float) -> str | None:
        """Map scene coordinates to ``cell:r:c`` / ``col:c`` / ``row:r``."""
        try:
            px, py = float(x), float(y)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(px) or not math.isfinite(py):
            return None
        self.clamp_scroll()
        if px < 0 or py < 0 or px >= self.viewport_width or py >= self.viewport_height:
            return None
        if py < self.header_height:
            if px < self.row_header_width:
                return None
            col = self._col_at_x(px)
            return None if col is None else f"col:{col}"
        if px < self.row_header_width:
            row = self._row_at_y(py)
            return None if row is None else f"row:{row}"
        row = self._row_at_y(py)
        col = self._col_at_x(px)
        if row is None or col is None:
            return None
        return f"cell:{row}:{col}"

    def hit_targets(self) -> dict[str, tuple[int | None, int | None]]:
        """Map visible hit IDs to ``(row, col)`` (``None`` where not applicable)."""
        self.clamp_scroll()
        rows = list(self.visible_row_range())
        cols = list(self.visible_col_range())
        targets: dict[str, tuple[int | None, int | None]] = {}
        for col in cols:
            targets[f"col:{col}"] = (None, col)
        for row in rows:
            targets[f"row:{row}"] = (row, None)
        for row in rows:
            for col in cols:
                targets[f"cell:{row}:{col}"] = (row, col)
        return targets

    @staticmethod
    def parse_hit_id(
        hit_id: str | None,
    ) -> tuple[str, int | None, int | None] | None:
        """Parse ``cell:r:c``, ``col:c`` or ``row:r`` into a target tuple."""
        if not isinstance(hit_id, str):
            return None
        parts = hit_id.split(":")
        if len(parts) == 2 and parts[0] in ("col", "row"):
            try:
                index = int(parts[1])
            except ValueError:
                return None
            if index < 0:
                return None
            if parts[0] == "col":
                return ("col", None, index)
            return ("row", index, None)
        if len(parts) == 3 and parts[0] == "cell":
            try:
                row, col = int(parts[1]), int(parts[2])
            except ValueError:
                return None
            if row < 0 or col < 0:
                return None
            return ("cell", row, col)
        return None

    def _valid_hit(
        self, hit_id: str | None
    ) -> tuple[str, int | None, int | None] | None:
        target = self.parse_hit_id(hit_id)
        if target is None:
            return None
        kind, row, col = target
        if kind == "cell":
            if (
                row is None
                or col is None
                or not 0 <= row < self.num_rows
                or not 0 <= col < self.num_columns
            ):
                return None
        elif kind == "col":
            if col is None or not 0 <= col < self.num_columns:
                return None
        elif kind == "row" and (row is None or not 0 <= row < self.num_rows):
            return None
        return target

    # -- selection and keyboard/pointer reducer -------------------------------
    def _clamp_cell(self, row: int, col: int) -> tuple[int, int] | None:
        rows, cols = self.num_rows, self.num_columns
        if rows <= 0 or cols <= 0:
            return None
        return (
            max(0, min(int(row), rows - 1)),
            max(0, min(int(col), cols - 1)),
        )

    def _valid_selected_cell(self) -> tuple[int, int] | None:
        cell = self.selected_cell
        if cell is None or len(cell) != 2:
            return None
        try:
            row, col = int(cell[0]), int(cell[1])
        except (TypeError, ValueError):
            return None
        if not 0 <= row < self.num_rows or not 0 <= col < self.num_columns:
            return None
        return row, col

    def select_cell(
        self,
        row: int,
        col: int,
        *,
        ensure_visible: bool = True,
        extend: bool = False,
    ) -> bool:
        """Select a cell, optionally extending a rectangular cell range."""
        cell = self._clamp_cell(row, col)
        if cell is None:
            self.clear_selection()
            return False
        r, c = cell
        anchor: tuple[int, int] | None = None
        if extend:
            if self.range_anchor is not None and self.range_end is not None:
                anchor = self.range_anchor
            elif self.selected_cell is not None:
                anchor = self._clamp_cell(*self.selected_cell)
            elif self.selected_column is not None:
                anchor = (0, int(self.selected_column))
            elif self.selected_row is not None:
                anchor = (int(self.selected_row), 0)
            else:
                base = self._base_cursor()
                anchor = base
        self.selected_cell = (r, c)
        self.selected_column = None
        self.selected_row = None
        self.cursor_row = r
        self.cursor_col = c
        if extend and anchor is not None:
            if anchor == (r, c):
                self.range_anchor = None
                self.range_end = None
            else:
                self.range_anchor = anchor
                self.range_end = (r, c)
        else:
            self.range_anchor = None
            self.range_end = None
        if ensure_visible:
            self.ensure_visible(r, c)
        return True

    def select_range(self, anchor: tuple[int, int], end: tuple[int, int]) -> bool:
        """Select a rectangular block between two clamped cells."""
        a = self._clamp_cell(*anchor)
        b = self._clamp_cell(*end)
        if a is None or b is None:
            return False
        self.selected_cell = b
        self.selected_column = None
        self.selected_row = None
        self.cursor_row, self.cursor_col = b
        if a == b:
            self.range_anchor = None
            self.range_end = None
        else:
            self.range_anchor = a
            self.range_end = b
        self.ensure_visible(b[0], b[1])
        return True

    def select_column(self, col: int) -> bool:
        """Select an entire column (from a header click)."""
        cols = self.num_columns
        if cols <= 0:
            self.clear_selection()
            return False
        c = _clamp_index(col, cols)
        self.selected_cell = None
        self.selected_row = None
        self.selected_column = c
        self.range_anchor = None
        self.range_end = None
        self.cursor_col = c
        if self.num_rows:
            self.cursor_row = _clamp_index(self.cursor_row, self.num_rows)
        self._ensure_col_visible(c)
        return True

    def select_row(self, row: int) -> bool:
        """Select an entire row (from a row-header click)."""
        rows = self.num_rows
        if rows <= 0:
            self.clear_selection()
            return False
        r = _clamp_index(row, rows)
        self.selected_cell = None
        self.selected_column = None
        self.selected_row = r
        self.range_anchor = None
        self.range_end = None
        self.cursor_row = r
        if self.num_columns:
            self.cursor_col = _clamp_index(self.cursor_col, self.num_columns)
        self._ensure_row_visible(r)
        return True

    def clear_selection(self) -> None:
        """Drop the active cell, range, column and row selection."""
        self.selected_cell = None
        self.selected_column = None
        self.selected_row = None
        self.range_anchor = None
        self.range_end = None

    def selection_hit_id(self) -> str | None:
        """Hit ID string for the active selection, if any."""
        cell = self._valid_selected_cell()
        if cell is not None:
            return f"cell:{cell[0]}:{cell[1]}"
        if (
            self.selected_column is not None
            and 0 <= int(self.selected_column) < self.num_columns
        ):
            return f"col:{int(self.selected_column)}"
        if (
            self.selected_row is not None
            and 0 <= int(self.selected_row) < self.num_rows
        ):
            return f"row:{int(self.selected_row)}"
        return None

    def _base_cursor(self) -> tuple[int, int] | None:
        rows, cols = self.num_rows, self.num_columns
        if rows <= 0 or cols <= 0:
            return None
        if self.selected_cell is not None:
            row, col = self.selected_cell
        elif self.selected_column is not None:
            row, col = self.cursor_row, self.selected_column
        elif self.selected_row is not None:
            row, col = self.selected_row, self.cursor_col
        else:
            row, col = self.cursor_row, self.cursor_col
        return _clamp_index(int(row), rows), _clamp_index(int(col), cols)

    def move_selection(self, d_row: int, d_col: int) -> bool:
        """Move the cursor by a row/column delta and select the new cell."""
        base = self._base_cursor()
        if base is None:
            return False
        row, col = base
        return self.select_cell(row + int(d_row), col + int(d_col))

    def _page_rows(self) -> int:
        avail = self.content_height
        if avail <= 0:
            return 1
        return max(1, int(avail // self.row_height))

    def move_page(self, pages: int) -> bool:
        """Page the selection by ``pages`` viewports (negative = up)."""
        base = self._base_cursor()
        if base is None:
            return False
        row, col = base
        return self.select_cell(row + int(pages) * self._page_rows(), col)

    def move_home(self, *, ctrl: bool = False) -> bool:
        """Move to column 0, or cell A1 with ``ctrl``."""
        base = self._base_cursor()
        if base is None:
            return False
        row, _ = base
        return self.select_cell(0, 0) if ctrl else self.select_cell(row, 0)

    def move_end(self, *, ctrl: bool = False) -> bool:
        """Move to the last column, or last populated cell with ``ctrl``."""
        base = self._base_cursor()
        if base is None:
            return False
        row, _ = base
        if ctrl:
            return self.select_cell(self.num_rows - 1, self.num_columns - 1)
        return self.select_cell(row, self.num_columns - 1)

    def move_tab(self, *, reverse: bool = False) -> bool:
        """Advance/retreat one cell, wrapping across rows."""
        base = self._base_cursor()
        if base is None:
            return False
        row, col = base
        cols = self.num_columns
        if not reverse:
            col += 1
            if col >= cols:
                col = 0
                row = min(self.num_rows - 1, row + 1)
        else:
            col -= 1
            if col < 0:
                col = cols - 1
                row = max(0, row - 1)
        return self.select_cell(row, col)

    def move_enter(self, *, reverse: bool = False) -> bool:
        """Commit-style vertical move (Enter moves down)."""
        base = self._base_cursor()
        if base is None:
            return False
        row, col = base
        return self.select_cell(row + (-1 if reverse else 1), col)

    def on_pointer(
        self,
        phase: str | Any,
        x: float | None = None,
        y: float | None = None,
        hit_id: str | None = None,
    ) -> str | None:
        """Reduce a pointer event to a selection action.

        Accepts primitive ``(phase, x, y, hit_id)`` arguments or a
        ``Scene2DPointerInput``-like object with those attributes.
        """
        if not isinstance(phase, str):
            event = phase
            phase = str(getattr(event, "phase", "down"))
            if hit_id is None:
                hit_id = getattr(event, "hit_id", None)
            if x is None:
                x = getattr(event, "x", None)
            if y is None:
                y = getattr(event, "y", None)
        if str(phase).lower() not in ("down", "up"):
            return None
        if isinstance(hit_id, str) and hit_id.startswith("resize:"):
            return None
        target = self._valid_hit(hit_id) if hit_id is not None else None
        if target is None and x is not None and y is not None:
            try:
                fx, fy = float(x), float(y)
            except (TypeError, ValueError):
                fx = fy = math.nan
            if math.isfinite(fx) and math.isfinite(fy):
                target = self._valid_hit(self.hit_test(fx, fy))
        if target is None:
            if hit_id is None and (x is None or y is None):
                return None
            if hit_id is not None and hit_id != "background" and x is None:
                return None
            if self.selection_hit_id() is None:
                return None
            self.clear_selection()
            return "clear"
        kind, row, col = target
        if kind == "cell" and row is not None and col is not None:
            return "select_cell" if self.select_cell(row, col) else None
        if kind == "col" and col is not None:
            return "select_column" if self.select_column(col) else None
        if kind == "row" and row is not None:
            return "select_row" if self.select_row(row) else None
        return None

    def on_key(self, key: str | Any, modifiers: Sequence[str] = ()) -> str | None:
        """Reduce a key event to navigation state changes or an action name.

        Accepts a key string plus modifiers or a ``Scene2DKeyInput``-like
        object.  Returns one of ``"move"``, ``"clear"``, ``"delete"``,
        ``"edit"`` or ``None``.
        """
        if not isinstance(key, str):
            event = key
            phase = str(getattr(event, "phase", "down")).lower()
            if phase not in ("", "down"):
                return None
            event_modifiers = getattr(event, "modifiers", None)
            if event_modifiers is not None:
                modifiers = event_modifiers
            key = str(getattr(event, "key", ""))
        if not key:
            return None
        if isinstance(modifiers, str):
            mods = {modifiers.lower()}
        else:
            mods = {str(item).lower() for item in (modifiers or ())}
        ctrl = bool(mods & {"ctrl", "control"})
        meta = bool(mods & {"meta", "cmd", "command"})
        alt = "alt" in mods or "option" in mods
        shift = "shift" in mods
        jump = ctrl or meta
        normalized = _KEY_ALIASES.get(key.lower(), key.lower() if len(key) > 1 else key)

        if normalized == "up":
            return "move" if self.move_selection(-1, 0) else None
        if normalized == "down":
            return "move" if self.move_selection(1, 0) else None
        if normalized == "left":
            return "move" if self.move_selection(0, -1) else None
        if normalized == "right":
            return "move" if self.move_selection(0, 1) else None
        if normalized == "home":
            return "move" if self.move_home(ctrl=jump) else None
        if normalized == "end":
            return "move" if self.move_end(ctrl=jump) else None
        if normalized == "pageup":
            return "move" if self.move_page(-1) else None
        if normalized == "pagedown":
            return "move" if self.move_page(1) else None
        if normalized == "tab":
            return "move" if self.move_tab(reverse=shift) else None
        if normalized == "enter":
            return "move" if self.move_enter(reverse=shift) else None
        if normalized == "escape":
            had_selection = self.selection_hit_id() is not None
            self.clear_selection()
            return "clear" if had_selection else None
        if normalized in ("delete", "backspace"):
            if self.selection_hit_id() is not None:
                return "delete"
            return None
        if normalized == "f2":
            return "edit" if self._base_cursor() is not None else None
        if (
            len(key) == 1
            and key.isprintable()
            and not (ctrl or meta or alt)
            and self._base_cursor() is not None
        ):
            return "edit"
        return None

    def next_revision(self) -> int:
        """Increment and return the scene revision counter."""
        self.revision = max(0, int(self.revision)) + 1
        return self.revision


def _clamp_index(index: int, count: int) -> int:
    if count <= 0:
        return 0
    return max(0, min(int(index), count - 1))


def _sdk() -> Any:
    return importlib.import_module("gpui_toolkit.scene2d")


def _visible_hit_targets(scene: WorksheetScene) -> tuple[list[int], list[int]]:
    return list(scene.visible_row_range()), list(scene.visible_col_range())


def build_scene(
    worksheet_or_scene: Worksheet | WorksheetScene,
    *,
    width: float | None = None,
    height: float | None = None,
    revision: int | None = None,
    scene_id: str | None = None,
    show_grid: bool = True,
    show_resizers: bool = False,
) -> Any:
    """Build a validated, virtualized ``Scene2D`` for a worksheet.

    Only visible cells/headers are emitted, so node count is bounded by the
    viewport rather than the sheet size.  Rebuilding with the same
    ``WorksheetScene`` increments its revision unless ``revision`` is given.
    """
    sdk = _sdk()
    implicit_sheet: Worksheet | None
    if isinstance(worksheet_or_scene, WorksheetScene):
        scene = worksheet_or_scene
        implicit_sheet = None
    elif isinstance(worksheet_or_scene, Worksheet):
        implicit_sheet = worksheet_or_scene
        scene = WorksheetScene(implicit_sheet)
    else:
        raise TypeError("build_scene expects a Worksheet or WorksheetScene")

    if scene_id is not None:
        cleaned = str(scene_id).strip()
        if not cleaned:
            raise ValueError("scene_id must not be empty")
        scene.scene_id = cleaned
    if width is not None:
        scene.viewport_width = _scene_dimension(width, scene.viewport_width, "width")
    if height is not None:
        scene.viewport_height = _scene_dimension(
            height, scene.viewport_height, "height"
        )
    scene.viewport_width = _scene_dimension(
        scene.viewport_width, DEFAULT_VIEWPORT_WIDTH, "width"
    )
    scene.viewport_height = _scene_dimension(
        scene.viewport_height, DEFAULT_VIEWPORT_HEIGHT, "height"
    )

    if revision is None:
        if implicit_sheet is not None:
            revisions = _IMPLICIT_REVISIONS.setdefault(implicit_sheet, {})
            revisions[scene.scene_id] = revisions.get(scene.scene_id, 0) + 1
            scene.revision = revisions[scene.scene_id]
        else:
            scene.next_revision()
    else:
        if isinstance(revision, bool) or not isinstance(revision, int) or revision <= 0:
            raise ValueError("revision must be a positive integer")
        scene.revision = revision
        if implicit_sheet is not None:
            revisions = _IMPLICIT_REVISIONS.setdefault(implicit_sheet, {})
            revisions[scene.scene_id] = revision

    scene.clamp_scroll()
    rows, cols = _visible_hit_targets(scene)
    width_value = scene.viewport_width
    height_value = scene.viewport_height
    theme = scene.theme
    sheet = scene.worksheet
    font_size = max(1.0, scene.font_size)
    padding = max(0.0, scene.cell_padding)
    text_offset_y = max(0.0, (scene.row_height - font_size * 1.2) / 2.0)
    header_text_offset_y = max(0.0, (scene.header_height - font_size * 1.2) / 2.0)
    content_width = scene.content_width
    content_height = scene.content_height
    col_x = {col: scene.column_x(col) for col in cols}

    selected_cell = scene._valid_selected_cell()
    selected_col = (
        int(scene.selected_column)
        if scene.selected_column is not None
        and 0 <= int(scene.selected_column) < scene.num_columns
        else None
    )
    selected_row = (
        int(scene.selected_row)
        if scene.selected_row is not None
        and 0 <= int(scene.selected_row) < scene.num_rows
        else None
    )
    active_cell = selected_cell
    active_col = selected_col if active_cell is None else None
    active_row = selected_row if active_cell is None and active_col is None else None
    selected_range = scene.selected_range()
    cell_range = (
        selected_range
        if selected_range is not None
        and active_cell is not None
        and selected_range
        != (active_cell[0], active_cell[1], active_cell[0], active_cell[1])
        else None
    )

    nodes: list[Any] = []
    range_fill = _blend(theme.selected, theme.bg, 0.55)

    def add_rect(
        node_id: str,
        x: float,
        y: float,
        rect_width: float,
        rect_height: float,
        *,
        fill: Any = None,
        stroke_color: str | None = None,
        stroke_width: float = 1.0,
        hit_id: str | None = None,
    ) -> None:
        stroke = (
            None
            if stroke_color is None
            else sdk.Stroke(stroke_color, float(stroke_width))
        )
        nodes.append(
            sdk.SceneRect(
                node_id,
                float(x),
                float(y),
                max(0.0, float(rect_width)),
                max(0.0, float(rect_height)),
                fill=fill,
                stroke=stroke,
                hit_id=hit_id,
            )
        )

    def add_text(
        node_id: str,
        x: float,
        y: float,
        content: str,
        *,
        color: str,
        hit_id: str | None = None,
    ) -> None:
        text = _truncate_text(_single_line(str(content)))
        if not text:
            return
        nodes.append(
            sdk.SceneText(
                node_id,
                float(x),
                float(y),
                text,
                float(font_size),
                color,
                hit_id=hit_id,
            )
        )

    # Background and frozen header panels.
    add_rect("ws-bg", 0.0, 0.0, width_value, height_value, fill=theme.bg)
    add_rect(
        "ws-header-corner-bg",
        0.0,
        0.0,
        scene.row_header_width,
        scene.header_height,
        fill=theme.header_bg,
    )
    add_rect(
        "ws-header-cols-bg",
        scene.row_header_width,
        0.0,
        content_width,
        scene.header_height,
        fill=theme.header_bg,
    )
    add_rect(
        "ws-header-rows-bg",
        0.0,
        scene.header_height,
        scene.row_header_width,
        content_height,
        fill=theme.header_bg,
    )

    # Visible cells and their text.
    for row in rows:
        y = scene.row_y(row)
        for col in cols:
            x = col_x[col]
            cell_width = scene.col_width(col)
            hit_id = f"cell:{row}:{col}"
            in_range = (
                cell_range is not None
                and cell_range[0] <= row <= cell_range[2]
                and cell_range[1] <= col <= cell_range[3]
            )
            is_selected = (
                (active_cell == (row, col))
                or (active_col == col)
                or (active_row == row)
            )
            if is_selected:
                cell_fill = theme.selected
            elif in_range:
                cell_fill = range_fill
            else:
                cell_fill = theme.bg
            add_rect(
                f"ws-cell-{row}-{col}",
                x,
                y,
                cell_width,
                scene.row_height,
                fill=cell_fill,
                hit_id=hit_id,
            )
            text = scene.display_text(row, col)
            if text:
                add_text(
                    f"ws-cell-text-{row}-{col}",
                    x + padding,
                    y + text_offset_y,
                    text,
                    color=theme.text,
                    hit_id=hit_id,
                )

    # Grid lines (content area plus header boundaries).
    if show_grid:
        line_stroke = sdk.Stroke(theme.grid, 1.0)
        nodes.append(
            sdk.SceneLine(
                "ws-grid-h-header",
                (0.0, scene.header_height),
                (width_value, scene.header_height),
                line_stroke,
            )
        )
        nodes.append(
            sdk.SceneLine(
                "ws-grid-v-header",
                (scene.row_header_width, 0.0),
                (scene.row_header_width, height_value),
                line_stroke,
            )
        )
        for row in rows:
            y = scene.row_y(row) + scene.row_height
            nodes.append(
                sdk.SceneLine(
                    f"ws-grid-h-{row}",
                    (scene.row_header_width, y),
                    (width_value, y),
                    line_stroke,
                )
            )
        for col in cols:
            x = col_x[col] + scene.col_width(col)
            nodes.append(
                sdk.SceneLine(
                    f"ws-grid-v-{col}",
                    (x, scene.header_height),
                    (x, height_value),
                    line_stroke,
                )
            )

    # Selection overlays.
    accent_stroke = sdk.Stroke(theme.accent, 2.0)
    if active_cell is not None:
        row, col = active_cell
        x = col_x.get(col, scene.column_x(col))
        nodes.append(
            sdk.SceneRect(
                "ws-sel",
                float(x),
                float(scene.row_y(row)),
                scene.col_width(col),
                scene.row_height,
                fill=None,
                stroke=accent_stroke,
                hit_id=f"cell:{row}:{col}",
            )
        )
    if cell_range is not None:
        r0, c0, r1, c1 = cell_range
        x0 = col_x.get(c0, scene.column_x(c0))
        y0 = scene.row_y(r0)
        x1 = col_x.get(c1, scene.column_x(c1)) + scene.col_width(c1)
        y1 = scene.row_y(r1) + scene.row_height
        nodes.append(
            sdk.SceneRect(
                "ws-sel-range",
                float(x0),
                float(y0),
                max(0.0, float(x1 - x0)),
                max(0.0, float(y1 - y0)),
                fill=None,
                stroke=accent_stroke,
                hit_id=f"cell:{active_cell[0]}:{active_cell[1]}",
            )
        )
    if active_cell is not None:
        pass
    elif active_col is not None:
        x = col_x.get(active_col, scene.column_x(active_col))
        nodes.append(
            sdk.SceneRect(
                "ws-sel-col",
                float(x),
                scene.header_height,
                scene.col_width(active_col),
                content_height,
                fill=None,
                stroke=accent_stroke,
            )
        )
    elif active_row is not None:
        nodes.append(
            sdk.SceneRect(
                "ws-sel-row",
                scene.row_header_width,
                float(scene.row_y(active_row)),
                content_width,
                scene.row_height,
                fill=None,
                stroke=accent_stroke,
            )
        )

    # Frozen row-number headers.
    for row in rows:
        y = scene.row_y(row)
        is_selected = active_row == row
        hit_id = f"row:{row}"
        add_rect(
            f"ws-row-{row}",
            0.0,
            y,
            scene.row_header_width,
            scene.row_height,
            fill=theme.selected if is_selected else theme.header_bg,
            stroke_color=theme.grid,
            hit_id=hit_id,
        )
        label = str(row + 1)
        label_width = len(label) * font_size * TEXT_WIDTH_FACTOR
        text_x = max(padding, scene.row_header_width - padding - label_width)
        add_text(
            f"ws-row-text-{row}",
            text_x,
            y + text_offset_y,
            label,
            color=theme.accent if is_selected else theme.text,
            hit_id=hit_id,
        )

    # Frozen column headers.
    for col in cols:
        x = col_x[col]
        col_width = scene.col_width(col)
        is_selected = active_col == col
        hit_id = f"col:{col}"
        add_rect(
            f"ws-col-{col}",
            x,
            0.0,
            col_width,
            scene.header_height,
            fill=theme.selected if is_selected else theme.header_bg,
            stroke_color=theme.grid,
            hit_id=hit_id,
        )
        add_text(
            f"ws-col-text-{col}",
            x + padding,
            header_text_offset_y,
            scene.header_text(col),
            color=theme.accent if is_selected else theme.text,
            hit_id=hit_id,
        )
        if show_resizers:
            handle_width = 4.0
            add_rect(
                f"ws-col-resize-{col}",
                x + max(0.0, col_width - handle_width),
                2.0,
                handle_width,
                max(0.0, scene.header_height - 4.0),
                fill=theme.grid,
                hit_id=f"resize:col:{col}",
            )

    label = _single_line(sheet.name).strip() or "Worksheet"
    return sdk.Scene2D(
        scene.scene_id,
        width_value,
        height_value,
        nodes,
        input=sdk.Scene2DInputConfig(
            pointer=True,
            continuous=False,
            capture=True,
            keyboard=True,
        ),
        revision=scene.revision,
        semantic=sdk.Scene2DSemantic(role="grid", label=label),
        background=theme.bg,
    )


__all__ = [
    "DEFAULT_CELL_PADDING",
    "DEFAULT_COL_WIDTH",
    "DEFAULT_FONT_SIZE",
    "DEFAULT_HEADER_HEIGHT",
    "DEFAULT_ROW_HEADER_WIDTH",
    "DEFAULT_ROW_HEIGHT",
    "DEFAULT_VIEWPORT_HEIGHT",
    "DEFAULT_VIEWPORT_WIDTH",
    "MAX_SCENE_DIMENSION",
    "WorksheetScene",
    "WorksheetTheme",
    "build_scene",
    "format_value",
    "worksheet_theme_for",
]
