"""Desktop-style GPUI view builders for GraphMatrix.

All functions here return declarative ``gpui_toolkit.ui`` nodes. State and
actions live in :mod:`graphmatrix.gpui.app`; this module only describes the
menu bar, toolbars, desktop panels, inspector, dialogs and workspace sections.
"""

from __future__ import annotations

import math
import re
import time
from dataclasses import replace
from typing import Any

from gpui_toolkit import section, ui
from gpui_toolkit.ui import MenuBarItem, MenuItem

from graphmatrix.core.analysis import fitting  # noqa: F401 - available forms
from graphmatrix.core.io.export import SUPPORTED_FORMATS
from graphmatrix.core.journals import journal_names
from graphmatrix.core.journals import preset as journal_preset
from graphmatrix.core.model import (
    GRAPH_TYPE_LABELS,
    GRAPH_TYPES,
    LINE_STYLES,
    SYMBOLS,
    TICK_DIRECTIONS,
    AxisScale,
    ColumnType,
    GraphType,
    PlotStyle,
    graph_type_label,
)
from graphmatrix.core.plot_themes import (
    PLOT_THEMES,
    resolve_theme,
    series_color,
)

from .analysis_ui import ANALYSIS_TOOLS
from .preferences import SHELL_THEMES

SCENE_WIDTH = 720.0
SCENE_HEIGHT = 480.0
WORKSHEET_WIDTH = 760.0
WORKSHEET_HEIGHT = 480.0
INSPECTOR_WIDTH = 308.0
INSPECTOR_RAIL_WIDTH = 42.0

INSPECTOR_SECTION_IDS = (
    "figure",
    "axes",
    "selection",
    "layers",
    "objects",
    "layout",
)
INSPECTOR_DEFAULT_EXPANDED = ("figure", "axes")

GRAPH_TYPE_DESCRIPTIONS = {
    "simple": "One panel with a single plot frame.",
    "stack": "Panels stacked vertically and sharing the X axis.",
    "stack-line": "One panel with one shared-X band per layer.",
    "double-y": "One panel with left and right Y axes.",
    "x-twin": "Panels side by side sharing the Y axis.",
    "grid": "An R x C grid of independent panels.",
}

SECTION_IDS = ("figure", "worksheet", "explorer", "analysis", "console", "timeline")
SECTION_LABELS = {
    "figure": "Figure",
    "worksheet": "Worksheet",
    "explorer": "Explorer",
    "analysis": "Analysis",
    "console": "Console",
    "timeline": "Timeline",
}
SECTION_PREFIX = {
    "figure": "",
    "worksheet": "ws-",
    "explorer": "exp-",
    "analysis": "ana-",
    "console": "con-",
    "timeline": "tml-",
}
SECTION_ROOT_ID = {
    "figure": "figure-root",
    "worksheet": "worksheet-content",
    "explorer": "explorer-content",
    "analysis": "analysis-content",
    "console": "console-content",
    "timeline": "timeline-content",
}
SECTION_MENUBAR_ID = {
    "figure": "app-menubar",
    "worksheet": "ws-menubar",
    "explorer": "exp-menubar",
    "analysis": "ana-menubar",
    "console": "con-menubar",
    "timeline": "tml-menubar",
}
SECTION_TOOLBAR_ID = {
    "figure": "figure-toolbar",
    "worksheet": "ws-toolbar",
    "explorer": "exp-toolbar",
    "analysis": "ana-toolbar",
    "console": "con-toolbar",
    "timeline": "tml-toolbar",
}
SECTION_STATUS_ID = {
    "figure": "figure-status",
    "worksheet": "worksheet-status",
    "explorer": "exp-status",
    "analysis": "ana-status",
    "console": "con-status",
    "timeline": "tml-status",
}
SECTION_MENU_ID = {
    "figure": "active-menu",
    "worksheet": "ws-active-menu",
    "explorer": "exp-active-menu",
    "analysis": "ana-active-menu",
    "console": "con-active-menu",
    "timeline": "tml-active-menu",
}

PLOT_STYLE_OPTIONS = tuple(
    (style.value, style.value.replace("-", " ").title()) for style in PlotStyle
)
CMAP_OPTIONS = (
    ("viridis", "Viridis"),
    ("plasma", "Plasma"),
    ("inferno", "Inferno"),
    ("magma", "Magma"),
    ("cividis", "Cividis"),
    ("coolwarm", "Coolwarm"),
    ("jet", "Jet"),
    ("turbo", "Turbo"),
    ("gray", "Gray"),
)
COLUMN_TYPE_OPTIONS = tuple((ct.value, ct.value) for ct in ColumnType)

_HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")


def _normalise_hex(value: Any, fallback: str = "#000000") -> str:
    """Return a host-compatible 6-digit lowercase hex colour."""
    text = str(value or "").strip()
    if text and _HEX_RE.match(text):
        if len(text) == 4:
            return "#" + "".join(ch * 2 for ch in text[1:]).lower()
        return text[:7].lower()
    return fallback


def _ti(
    node_id: str,
    label: str,
    value: Any,
    commit_action: str,
    *,
    placeholder: str | None = None,
    help: str | None = None,
    width: float | None = None,
) -> Any:
    return ui.text_input(
        id=node_id,
        label=label,
        value="" if value is None else str(value),
        placeholder=placeholder,
        commit_action=commit_action,
        help=help,
        width=width,
    )


def _sel(
    node_id: str,
    label: str,
    value: Any,
    options: Any,
    action: str,
    *,
    help: str | None = None,
    width: float | None = None,
) -> Any:
    return ui.select(
        id=node_id,
        label=label,
        value="" if value is None else str(value),
        options=list(options),
        action=action,
        help=help,
        width=width,
    )


def _chk(
    node_id: str,
    label: str,
    value: bool,
    action: str,
    *,
    help: str | None = None,
) -> Any:
    return ui.checkbox(
        id=node_id,
        label=label,
        value=bool(value),
        action=action,
        help=help,
    )


def _num(
    node_id: str,
    label: str,
    value: Any,
    commit_action: str,
    *,
    minimum: float | None = None,
    maximum: float | None = None,
    step: float | None = 1.0,
    precision: int | None = None,
    unit: str | None = None,
    help: str | None = None,
    placeholder: str | None = None,
    width: float | None = None,
    allow_blank: bool = False,
    action: str | None = None,
) -> Any:
    """Build a native number input, falling back to text for optional blanks."""
    safe_step = step if step is not None and step > 0 else 1.0
    if allow_blank:
        rendered = "" if value is None else str(value)
        return ui.number_input(
            id=node_id,
            label=label,
            value=rendered,
            placeholder=placeholder,
            action=action,
            commit_action=commit_action,
            minimum=minimum,
            maximum=maximum,
            step=safe_step,
            precision=precision,
            unit=unit,
            help=help,
            width=width,
        )
    numeric: int | float | str
    if isinstance(value, bool):
        numeric = int(value)
    elif isinstance(value, (int, float)) and math.isfinite(float(value)):
        numeric = (
            round(float(value))
            if precision == 0
            else (int(value) if isinstance(value, int) else float(value))
        )
    else:
        text = str(value if value is not None else "").strip()
        try:
            number = float(text)
        except ValueError:
            numeric = text
        else:
            if not math.isfinite(number):
                numeric = text
            elif precision == 0 or (number.is_integer() and precision is None):
                numeric = round(number)
            else:
                numeric = number
    return ui.number_input(
        id=node_id,
        label=label,
        value=numeric,
        action=action or commit_action,
        commit_action=commit_action,
        minimum=minimum,
        maximum=maximum,
        step=safe_step,
        precision=precision,
        unit=unit,
        help=help,
        placeholder=placeholder,
        width=width,
    )


def _toggle(
    node_id: str,
    label: str,
    value: bool,
    action: str,
    *,
    help: str | None = None,
) -> Any:
    return ui.toggle(
        id=node_id,
        label=label,
        value=bool(value),
        action=action,
        help=help,
    )


def _grid(children: list[Any], columns: int = 2) -> Any:
    if not children:
        return ui.text("", tone="secondary")
    if len(children) == 1 or columns <= 1:
        return ui.vstack(children, gap=8.0)
    return ui.grid(children, columns=columns, gap=8.0)


def _flatten_menu_items(items: Any, prefix: str = "") -> list[Any]:
    """Flatten nested submenu items because the native Menu is single-level."""
    flat: list[Any] = []
    for item in items:
        if item.separator:
            flat.append(item)
            continue
        item_id = f"{prefix}{item.id}"
        if item.children:
            flat.append(
                MenuItem(
                    id=f"__heading__{item_id}",
                    label=item.label,
                    disabled=True,
                )
            )
            flat.extend(_flatten_menu_items(item.children))
        else:
            flat.append(replace(item, id=item_id, children=()))
    return flat


class DesktopViews:
    """Builds declarative GPUI nodes from the application state."""

    def __init__(self, app: Any) -> None:
        self.app = app

    # -- section assembly ---------------------------------------------------
    def build_sections(self) -> list[Any]:
        return [
            section("figure", SECTION_LABELS["figure"], self.figure_root()),
            section("worksheet", SECTION_LABELS["worksheet"], self.worksheet_root()),
            section("explorer", SECTION_LABELS["explorer"], self.explorer_root()),
            section("analysis", SECTION_LABELS["analysis"], self.analysis_root()),
            section("console", SECTION_LABELS["console"], self.console_root()),
            section("timeline", SECTION_LABELS["timeline"], self.timeline_root()),
        ]

    # -- chrome: menu bar, toolbar, palette, status ------------------------
    def _shortcut(self, action_id: str) -> str | None:
        registry = self.app._actions
        if registry is None:
            return None
        return registry.shortcut_for(action_id)

    def _mi(
        self,
        item_id: str,
        label: str,
        *,
        shortcut: bool = True,
        checkbox: bool = False,
        checked: bool = False,
        disabled: bool = False,
        children: tuple[Any, ...] = (),
    ) -> Any:
        return MenuItem(
            id=item_id,
            label=label,
            shortcut=self._shortcut(item_id) if shortcut else None,
            checkbox=checkbox,
            checked=checked,
            disabled=disabled,
            children=children,
        )

    def _menubar_items(self) -> list[Any]:
        app = self.app
        state = app.state
        graph = state.active_graph
        prefs = app.prefs
        recent = app.recent_projects()

        recent_items = tuple(
            self._mi(
                f"file.open_recent:{index}", app._recent_label(path), shortcut=False
            )
            for index, path in enumerate(recent)
        ) or (
            self._mi(
                "file.no_recent", "No recent projects", shortcut=False, disabled=True
            ),
        )
        theme_items = tuple(
            self._mi(
                f"view.theme:{theme_id}",
                theme_id.replace("-", " ").title(),
                shortcut=False,
                checkbox=True,
                checked=theme_id == state.app_theme,
            )
            for theme_id in sorted(app._theme_ids())
        )
        graph_type_items = tuple(
            self._mi(
                f"graph.type:{gtype.value}",
                GRAPH_TYPE_LABELS[gtype.value],
                shortcut=False,
                checkbox=True,
                checked=bool(graph and graph.graph_type == gtype.value),
                disabled=graph is None,
            )
            for gtype in GRAPH_TYPES
        )
        journal_items = tuple(
            self._mi(
                f"graph.journal:{name}",
                name,
                shortcut=False,
                checkbox=True,
                checked=bool(graph and graph.journal_preset == name),
                disabled=graph is None,
            )
            for name in journal_names()
        )
        plot_theme_items = (
            self._mi(
                "graph.plot_theme:__app__",
                "Follow app theme",
                shortcut=False,
                checkbox=True,
                checked=bool(graph and not graph.plot_theme),
                disabled=graph is None,
            ),
            *(
                self._mi(
                    f"graph.plot_theme:{theme_id}",
                    theme.label,
                    shortcut=False,
                    checkbox=True,
                    checked=bool(graph and graph.plot_theme == theme_id),
                    disabled=graph is None,
                )
                for theme_id, theme in PLOT_THEMES.items()
            ),
        )
        analysis_items = tuple(
            self._mi(f"analyze.open:{tool_id}", spec.label, shortcut=False)
            for tool_id, spec in ANALYSIS_TOOLS.items()
        )
        file_items = (
            self._mi("file.new", "New Project"),
            self._mi("ui.open_project", "Open Project..."),
            self._mi(
                "file.recent",
                "Open Recent",
                shortcut=False,
                children=recent_items,
            ),
            MenuItem.divider(),
            self._mi("ui.save", "Save Project"),
            self._mi("file.save_as", "Save Project As..."),
            MenuItem.divider(),
            self._mi("file.import", "Import Data..."),
            self._mi("tools.batch", "Batch Import..."),
            MenuItem.divider(),
            self._mi("ui.export", "Export Active Graph..."),
            self._mi("export.all_graphs", "Export All Graphs..."),
            self._mi("export.sheet", "Export Worksheet as CSV..."),
            self._mi("export.script", "Export Project as Python Script..."),
            self._mi("export.bundle", "Export Analysis Bundle..."),
            MenuItem.divider(),
            self._mi("file.close", "Close Dialog"),
            self._mi("file.exit", "Exit"),
        )
        edit_items = (
            self._mi("ui.undo", "Undo", disabled=not state.commands.can_undo),
            self._mi("ui.redo", "Redo", disabled=not state.commands.can_redo),
            self._mi("edit.timeline", "Timeline..."),
            MenuItem.divider(),
            self._mi("ui.edit_inline", "Rename / Edit Selected Text"),
            self._mi("ui.delete", "Delete Selected Object"),
            MenuItem.divider(),
            self._mi("tools.run_macro", "Run Script..."),
        )
        data_items = (
            self._mi("data.add_workbook", "Add Workbook"),
            self._mi("data.add_worksheet", "Add Worksheet"),
            self._mi("data.add_graph", "Add Graph"),
            self._mi("graph.new_from_data", "New Graph From Data"),
            self._mi("data.sample", "Add Sample Data"),
            MenuItem.divider(),
            self._mi("graph.add_plot_dialog", "Add Plot..."),
            self._mi("ui.add_layer", "Add Layer"),
            self._mi("graph.add_annotation", "Add Annotation"),
            self._mi("graph.add_ref_line", "Add H Reference Line"),
            self._mi("ui.add_vline", "Add V Reference Line"),
            MenuItem.divider(),
            self._mi("data.add_row", "Add Row at End"),
            self._mi("data.add_column", "Add Column at End"),
            self._mi("data.insert_row", "Insert Row Above Selection"),
            self._mi("data.insert_row_below", "Insert Row Below Selection"),
            self._mi("data.delete_rows", "Delete Selected Rows"),
            self._mi("data.delete_columns", "Delete Selected Columns"),
        )
        graph_items = (
            self._mi(
                "graph.type", "Graph Type", shortcut=False, children=graph_type_items
            ),
            self._mi(
                "graph.journal",
                "Journal Preset",
                shortcut=False,
                children=journal_items,
            ),
            self._mi(
                "graph.plot_theme_menu",
                "Plot Theme",
                shortcut=False,
                children=plot_theme_items,
            ),
            MenuItem.divider(),
            self._mi("graph.add_plot_dialog", "Add Plot..."),
            self._mi("ui.add_layer", "Add Layer"),
            self._mi("graph.new_from_data", "New Graph From Data"),
            self._mi("graph.add_annotation", "Add Annotation"),
            self._mi("graph.add_ref_line", "Add Reference Line"),
            MenuItem.divider(),
            self._mi(
                "ui.toggle_grid",
                "Show Grid",
                checkbox=True,
                checked=bool(graph and graph.show_grid),
            ),
            self._mi(
                "graph.hover",
                "Data Readout (Hover)",
                checkbox=True,
                checked=bool(state.hover_enabled),
            ),
            MenuItem.divider(),
            self._mi("ui.zoom_in", "Zoom In"),
            self._mi("ui.zoom_out", "Zoom Out"),
            self._mi("ui.fit", "Fit Figure"),
            MenuItem.divider(),
            self._mi("graph.save_template", "Save Style Template..."),
            self._mi("graph.apply_template", "Apply Style Template..."),
            self._mi("graph.palette", "Plot Colour Palette..."),
        )
        analyze_items = (
            *analysis_items,
            MenuItem.divider(),
            self._mi(
                "analyze.digitize", "Digitize Curve from Image...", shortcut=False
            ),
            self._mi("analyze.smooth", "Smooth Curve...", shortcut=False),
            MenuItem.divider(),
            self._mi(
                "tools.batch_analysis", "Batch Analysis (Recipe)...", shortcut=False
            ),
        )
        export_items = (
            self._mi("ui.export", "Export Active Graph..."),
            self._mi("export.all_graphs", "Export All Graphs..."),
            self._mi("export.sheet", "Export Worksheet as CSV..."),
            MenuItem.divider(),
            self._mi("export.script", "Export Project as Python Script..."),
            self._mi("export.bundle", "Export Analysis Bundle..."),
        )
        view_items = (
            self._mi("view.theme", "Theme", shortcut=False, children=theme_items),
            self._mi("view.preferences", "Preferences..."),
            self._mi("view.reset_layout", "Reset Workspace Layout"),
            MenuItem.divider(),
            self._mi(
                "ui.toggle_grid",
                "Show Grid",
                checkbox=True,
                checked=bool(graph and graph.show_grid),
            ),
            self._mi(
                "graph.hover",
                "Data Readout (Hover)",
                checkbox=True,
                checked=bool(state.hover_enabled),
            ),
            self._mi("ui.zoom_in", "Zoom In"),
            self._mi("ui.zoom_out", "Zoom Out"),
            self._mi("ui.fit", "Fit Figure"),
            MenuItem.divider(),
            self._mi("view.versions", "Project Versions..."),
            self._mi("edit.timeline", "Timeline..."),
            self._mi("tools.console", "Python Console"),
            MenuItem.divider(),
            self._mi("view.next_tab", "Next Graph"),
            self._mi("view.prev_tab", "Previous Graph"),
        )
        tools_items = (
            self._mi("tools.palette", "Command Palette..."),
            self._mi(
                "tools.console",
                "Python Console",
                checkbox=True,
                checked=bool(app.open_dialog == "console"),
            ),
            self._mi("tools.methods", "Analysis Methods..."),
            MenuItem.divider(),
            self._mi(
                "tools.record",
                "Record Macro",
                checkbox=True,
                checked=bool(app.recorder.active),
            ),
            self._mi("tools.save_macro", "Save Recorded Macro..."),
            self._mi("tools.run_macro", "Run Script..."),
            MenuItem.divider(),
            self._mi("tools.batch", "Batch Import..."),
            self._mi("tools.batch_analysis", "Batch Analysis (Recipe)..."),
            self._mi("tools.live", "Live Data..."),
            MenuItem.divider(),
            self._mi("analyze.digitize", "Digitize Curve from Image..."),
        )
        help_items = (
            self._mi("help.guide", "User Guide"),
            self._mi("help.log", "Open Log Folder"),
            MenuItem.divider(),
            self._mi("help.shortcuts", "Keyboard Shortcuts..."),
            self._mi("help.about", "About GraphMatrix"),
        )
        del prefs  # retained in state; pref values are read lazily by dialogs
        return [
            MenuBarItem("file", "File", list(file_items)),
            MenuBarItem("edit", "Edit", list(edit_items)),
            MenuBarItem("data", "Data", list(data_items)),
            MenuBarItem("graph", "Graph", list(graph_items)),
            MenuBarItem("analyze", "Analyze", list(analyze_items)),
            MenuBarItem("export", "Export", list(export_items)),
            MenuBarItem("view", "View", list(view_items)),
            MenuBarItem("tools", "Tools", list(tools_items)),
            MenuBarItem("help", "Help", list(help_items)),
        ]

    def menubar(self, sec: str = "figure") -> Any:
        # The host menu bar paints its dropdown in-flow underneath following
        # siblings, so the shell renders the bar without its inline dropdown
        # and shows ``active_menu_panel`` directly below the bar instead.
        return ui.menu_bar(
            id=SECTION_MENUBAR_ID[sec],
            items=self._menubar_items(),
            active_menu=None,
            action="ui.menu_select",
            toggle_action="ui.menu_toggle",
        )

    def active_menu_panel(self, sec: str = "figure") -> Any:
        app = self.app
        panel_id = SECTION_MENU_ID[sec]
        active_id = app.active_menu
        if not active_id:
            return ui.text("", id=panel_id)
        active = next(
            (menu for menu in self._menubar_items() if menu.id == active_id),
            None,
        )
        if active is None:
            return ui.text("", id=panel_id)
        items = _flatten_menu_items(list(active.items))
        return ui.card(
            [
                ui.hstack(
                    [
                        ui.badge(f"{active.label} menu", tone="info"),
                        ui.button(
                            "Close",
                            id=f"{panel_id}-close",
                            action="ui.menu_toggle",
                        ),
                    ],
                    gap=6.0,
                ),
                ui.menu(
                    id=f"{panel_id}-list",
                    items=items,
                    min_width=320.0,
                    action="ui.menu_select",
                    close_action="ui.menu_toggle",
                ),
            ],
            id=panel_id,
            width=380.0,
        )

    def _tb(
        self,
        sec: str,
        slug: str,
        label: str,
        action: str,
        *,
        selected: bool = False,
        disabled: bool = False,
        tooltip: str | None = None,
    ) -> Any:
        button_id = f"{SECTION_PREFIX[sec]}tb-{slug}"
        button = ui.button(
            label,
            id=button_id,
            action=action,
            selected=selected,
            disabled=disabled,
        )
        description = tooltip
        registry = self.app._actions
        if description is None and registry is not None:
            spec = registry.get(action)
            if spec is not None:
                description = spec.description or spec.label
        if not description:
            description = label
        shortcut = self._shortcut(action)
        if shortcut:
            description = f"{description} ({shortcut})"
        return ui.tooltip(
            button,
            description,
            id=f"{button_id}-tooltip",
            placement="bottom",
            delay_ms=350,
        )

    def toolbar(self, sec: str = "figure") -> Any:
        app = self.app
        state = app.state
        graph = state.active_graph
        sheet = app._current_sheet()
        palette_open = bool(app._palette and app._palette.is_open)
        buttons: list[Any] = []

        def tool(
            slug: str,
            label: str,
            action: str,
            *,
            selected: bool = False,
            disabled: bool = False,
            tooltip: str | None = None,
        ) -> None:
            buttons.append(
                self._tb(
                    sec,
                    slug,
                    label,
                    action,
                    selected=selected,
                    disabled=disabled,
                    tooltip=tooltip,
                )
            )

        def gap() -> None:
            buttons.append(ui.divider(width=1.0, height=24.0))

        def zoom_cluster() -> None:
            gap()
            tool(
                "zoom-out",
                "-",
                "ui.zoom_out",
                disabled=graph is None,
                tooltip="Zoom out of the active graph.",
            )
            buttons.append(
                ui.text(
                    f"{state.zoom:.0%}",
                    id=f"{SECTION_PREFIX[sec]}zoom-readout",
                    tone="secondary",
                )
            )
            tool(
                "zoom-in",
                "+",
                "ui.zoom_in",
                disabled=graph is None,
                tooltip="Zoom in on the active graph.",
            )
            tool(
                "fit",
                "Fit",
                "ui.fit",
                disabled=graph is None,
                tooltip="Fit the figure to the canvas.",
            )

        if sec == "figure":
            tool(
                "undo",
                "Undo",
                "ui.undo",
                disabled=not state.commands.can_undo,
                tooltip="Undo the last edit.",
            )
            tool(
                "redo",
                "Redo",
                "ui.redo",
                disabled=not state.commands.can_redo,
                tooltip="Redo the last undone edit.",
            )
            gap()
            tool(
                "mode-select",
                "Select",
                "ui.tool_select",
                selected=app.tool_mode == "select",
                tooltip="Select and drag objects directly on the figure.",
            )
            tool(
                "mode-pan",
                "Pan",
                "ui.tool_pan",
                selected=app.tool_mode == "pan",
                disabled=graph is None,
                tooltip="Drag to pan the figure view.",
            )
            tool(
                "mode-text",
                "Text",
                "ui.tool_text",
                selected=app.tool_mode == "text",
                disabled=graph is None,
                tooltip="Click the figure to place an annotation.",
            )
            gap()
            tool(
                "add-plot",
                "Add plot",
                "ui.add_plot",
                disabled=graph is None,
                tooltip="Add a plot from worksheet columns to the active graph.",
            )
            tool(
                "add-layer",
                "Add layer",
                "ui.add_layer",
                disabled=graph is None,
                tooltip="Add a new layer / panel to the active graph.",
            )
            tool(
                "annotate",
                "Annotate",
                "ui.add_annotation",
                disabled=graph is None,
                tooltip="Add a text annotation to the active graph.",
            )
            tool(
                "hline",
                "H-Line",
                "ui.add_hline",
                disabled=graph is None,
                tooltip="Add a horizontal reference line.",
            )
            tool(
                "vline",
                "V-Line",
                "ui.add_vline",
                disabled=graph is None,
                tooltip="Add a vertical reference line.",
            )
            zoom_cluster()
            gap()
            tool(
                "grid",
                "Grid",
                "ui.toggle_grid",
                selected=bool(graph and graph.show_grid),
                disabled=graph is None,
                tooltip="Show or hide the graph grid.",
            )
            tool(
                "readout",
                "Readout",
                "ui.toggle_hover",
                selected=bool(state.hover_enabled),
                tooltip="Show or hide the hover data readout.",
            )
            tool(
                "properties",
                "Properties",
                "ui.toggle_inspector",
                selected=bool(app.inspector_visible),
                tooltip="Show or hide the properties panel.",
            )
        elif sec == "worksheet":
            tool(
                "undo",
                "Undo",
                "ui.undo",
                disabled=not state.commands.can_undo,
            )
            tool(
                "redo",
                "Redo",
                "ui.redo",
                disabled=not state.commands.can_redo,
            )
            gap()
            tool(
                "add-row",
                "Add row",
                "data.add_row",
                disabled=sheet is None,
                tooltip="Append a row at the end of the active worksheet.",
            )
            tool(
                "add-col",
                "Add column",
                "data.add_column",
                disabled=sheet is None,
                tooltip="Append a Y column to the active worksheet.",
            )
            tool(
                "insert-row",
                "Insert row",
                "data.insert_row",
                disabled=sheet is None,
                tooltip="Insert a row above the selected row.",
            )
            tool(
                "delete",
                "Delete",
                "data.delete_rows",
                disabled=sheet is None,
                tooltip="Delete the selected worksheet rows.",
            )
            tool(
                "fill",
                "Fill column",
                "ui.ws_fill_dialog",
                disabled=app._current_column() is None,
                tooltip="Fill the selected column with generated values.",
            )
            tool(
                "formula",
                "Formula",
                "ui.ws_formula_dialog",
                disabled=app._current_column() is None,
                tooltip="Set a sandboxed NumPy formula for the selected column.",
            )
            tool(
                "plot-col",
                "Plot selected",
                "ui.plot_selected_column",
                disabled=app._current_column() is None,
                tooltip="Plot the selected column on the active graph.",
            )
            tool(
                "export-csv",
                "Export CSV",
                "export.sheet",
                disabled=sheet is None,
                tooltip="Export the active worksheet as CSV.",
            )
        elif sec == "explorer":
            tool("new-workbook", "New workbook", "data.add_workbook")
            tool("new-sheet", "New sheet", "data.add_worksheet")
            tool("new-graph", "New graph", "data.add_graph")
            gap()
            tool("sample", "Sample data", "data.sample")
            tool("import", "Import", "file.import")
            tool(
                "export",
                "Export",
                "ui.export",
                disabled=graph is None,
                tooltip="Export the active graph.",
            )
            gap()
            tool("versions", "Versions", "view.versions")
        elif sec == "analysis":
            tool("methods", "Methods", "tools.methods")
            tool("digitize", "Digitize", "analyze.digitize")
            tool(
                "batch-analysis",
                "Batch analysis",
                "tools.batch_analysis",
            )
            tool("results-log", "Results log", "help.log")
            gap()
            tool(
                "export-results",
                "Export results",
                "export.bundle",
                disabled=state.project is None,
                tooltip="Export the project and analysis bundle.",
            )
            tool(
                "annotate-result",
                "Annotate on graph",
                "ui.analysis_annotate",
                disabled=app._active_result() is None or graph is None,
                tooltip="Add the analysis summary as an annotation on the active graph.",
            )
            tool(
                "plot-result",
                "Plot on active graph",
                "ui.analysis_plot_curve",
                selected=True,
                disabled=app._active_result() is None or graph is None,
                tooltip="Add and plot the result curve on the active graph.",
            )
        elif sec == "console":
            tool("run-script", "Run script", "tools.run_macro")
            tool("stop", "Clear", "ui.console_clear")
            gap()
            tool(
                "record",
                "Record macro",
                "tools.record",
                selected=bool(app.recorder and app.recorder.active),
                tooltip="Record edits as a runnable Python macro.",
            )
            tool("save-macro", "Save macro", "tools.save_macro")
            tool("run-macro", "Run macro", "tools.run_macro")
            buttons.append(
                ui.badge(
                    app.console_runtime.python_version
                    if app.console_runtime is not None
                    and hasattr(app.console_runtime, "python_version")
                    else "Python 3",
                    tone="neutral",
                )
            )
        elif sec == "timeline":
            tool(
                "restore",
                "Restore step",
                "ui.timeline_restore",
            )
            tool("create-version", "Create version", "ui.timeline_create_version")
            tool("copy-snippet", "Copy snippet", "ui.timeline_copy")
            tool("compare", "Compare", "ui.timeline_compare")
            gap()
            buttons.append(ui.badge("main", tone="info"))
        if sec != "figure":
            gap()
            tool(
                "palette",
                "Commands",
                "ui.command_palette",
                selected=palette_open,
                tooltip="Search and run any GraphMatrix command.",
            )
        if app.recorder.active:
            buttons.append(
                ui.badge(
                    "Recording", tone="warning", id=f"{SECTION_PREFIX[sec]}rec-badge"
                )
            )
        return ui.wrap(buttons, id=SECTION_TOOLBAR_ID[sec], gap=2.0)

    def palette_container(self, sec: str = "figure") -> Any:
        app = self.app
        palette = app._palette
        prefix = SECTION_PREFIX[sec]
        container_id = (
            "palette-content" if sec == "figure" else f"{prefix}palette-content"
        )
        if palette is None or not palette.is_open:
            return ui.text("", id=container_id)
        return ui.vstack(
            [
                ui.card(
                    [
                        ui.text_input(
                            id=f"{prefix}palette-query",
                            label="Command",
                            value=palette.query,
                            placeholder="Type a command...",
                            action="ui.palette_query",
                            commit_action="ui.palette_confirm",
                            help="Type to filter; Enter runs the selected result.",
                        ),
                        self.palette_results(sec),
                        ui.hstack(
                            [
                                ui.button(
                                    "Close",
                                    id=f"{prefix}palette-close",
                                    action="ui.palette_close",
                                ),
                            ],
                            gap=6.0,
                        ),
                    ],
                    title="Command Palette",
                )
            ],
            id=container_id,
            gap=4.0,
        )

    def palette_results(self, sec: str = "figure") -> Any:
        palette = self.app._palette
        prefix = SECTION_PREFIX[sec]
        results_id = (
            "palette-results" if sec == "figure" else f"{prefix}palette-results"
        )
        items: list[Any] = []
        if palette is not None:
            for index, spec in enumerate(palette.results[:12]):
                shortcut = palette.registry.shortcut_for(spec.id)
                label = f"{spec.label} ({shortcut})" if shortcut else spec.label
                if index == palette.selected_index:
                    label = "> " + label
                button_id = (
                    f"palette-result-{spec.id}"
                    if sec == "figure"
                    else f"{prefix}palette-result-{spec.id}"
                )
                items.append(
                    ui.button(
                        label,
                        id=button_id,
                        action="ui.palette_run",
                        selected=index == palette.selected_index,
                        disabled=not spec.enabled,
                    )
                )
        if not items:
            items.append(
                ui.empty_state(
                    "No matching commands",
                    description="Try a different search term or check the command name.",
                )
            )
        return ui.vstack(items, id=results_id, gap=4.0)

    def status_bar(self, sec: str = "figure") -> Any:
        app = self.app
        prefix = SECTION_PREFIX[sec]
        status_id = SECTION_STATUS_ID[sec]
        info_id = f"{prefix}status-info"
        left: list[Any] = [
            ui.badge("● Ready", tone="success"),
            ui.text(app._status_text_for(sec), id=status_id, tone="primary"),
            ui.text(app._status_info_for(sec), id=info_id, tone="secondary"),
        ]
        right: list[Any] = []
        if app._live_feeds:
            right.append(ui.spinner("Tailing"))
            right.append(ui.badge(f"LIVE · {len(app._live_feeds)}", tone="warning"))
        autosave = app._status_autosave_text()
        if autosave:
            right.append(ui.badge(autosave, id=f"{prefix}-autosave", tone="neutral"))
        context = app._status_context_text(sec)
        if context:
            right.append(ui.text(context, tone="secondary"))
        if app.state.dirty:
            right.append(
                ui.badge(
                    "Unsaved changes",
                    id=f"{prefix}-unsaved-badge",
                    tone="warning",
                )
            )
        row = (
            ui.hstack([*left, *right], gap=10.0) if right else ui.hstack(left, gap=10.0)
        )
        return ui.vstack(
            [ui.divider(), row],
            id=f"{prefix}status-bar",
            gap=4.0,
        )

    def dialog_slot(self, sec: str = "figure") -> Any:
        app = self.app
        prefix = SECTION_PREFIX[sec]
        slot_id = "dialog-slot" if sec == "figure" else f"{prefix}dialog-slot"
        if app.open_dialog and app._dialog_section == sec:
            return ui.vstack(
                [self.dialog_node(sec)],
                id=slot_id,
                gap=0.0,
                width=700.0,
                height=540.0,
            )
        return ui.text("", id=slot_id)

    # -- figure workspace ---------------------------------------------------
    def _header(self, sec: str, subtitle: str) -> Any:
        return ui.section_header(
            SECTION_LABELS[sec],
            subtitle,
            id=f"{sec}-header",
        )

    def _theme_foreground(self, graph: Any) -> str:
        _background, foreground, _grid = resolve_theme(
            str(getattr(graph, "plot_theme", "") or ""),
            self.app.state.app_theme,
        )
        return foreground

    def _color_field(
        self,
        node_id: str,
        label: str,
        value: Any,
        commit_action: str,
        target: str,
        *,
        fallback: str = "#000000",
        extra_buttons: list[Any] | None = None,
    ) -> Any:
        """Compact hex entry with a button that opens the native colour picker."""
        effective = (
            _normalise_hex(value, fallback)
            if not str(value or "").strip()
            else str(value)
        )
        actions: list[Any] = [
            ui.button(
                "Pick colour...",
                id=f"{node_id}-pick",
                action=f"ui.edit_color:{target}",
            )
        ]
        if extra_buttons:
            actions.extend(extra_buttons)
        return ui.vstack(
            [
                _ti(
                    node_id,
                    label,
                    effective,
                    commit_action,
                    placeholder="#rrggbb",
                ),
                ui.wrap(actions, gap=4.0),
            ],
            gap=4.0,
        )

    def figure_root(self) -> Any:
        return ui.vstack(
            [
                self.menubar("figure"),
                self.active_menu_panel("figure"),
                self.toolbar("figure"),
                self.palette_container("figure"),
                self.dialog_slot("figure"),
                ui.hstack(
                    [self.canvas_host(), self.inspector_container()],
                    id="figure-workspace",
                    gap=12.0,
                ),
                self.status_bar("figure"),
            ],
            gap=8.0,
            id=SECTION_ROOT_ID["figure"],
        )

    def canvas_tabs(self) -> Any:
        app = self.app
        state = app.state
        tabs: list[Any] = []
        for index, graph in enumerate(state.project.graphs):
            active = graph is state.active_graph
            label = graph.title or graph.name
            marker = "●" if active else "○"
            tabs.append(
                ui.button(
                    f"{marker} {label}",
                    id=f"figure-graph-tab-{index}",
                    action=f"ui.select_graph_tab:{graph.name}",
                    selected=active,
                )
            )
        tabs.append(ui.button("+", id="figure-add-graph-tab", action="data.add_graph"))
        return ui.wrap(tabs, id="figure-canvas-tabs", gap=4.0)

    def canvas_host(self) -> Any:
        app = self.app
        layout = app._layout
        if layout is None or app._scene is None:
            return ui.vstack(
                [
                    self.canvas_tabs(),
                    ui.card(
                        [
                            ui.empty_state(
                                "No graph to display",
                                description=(
                                    "Add a graph or open a project to start editing "
                                    "the figure directly on the canvas."
                                ),
                                action=ui.button(
                                    "Add Graph",
                                    id="empty-add-graph",
                                    action="data.add_graph",
                                ),
                            ),
                            ui.hstack(
                                [
                                    ui.button(
                                        "Open Project",
                                        id="empty-open",
                                        action="ui.open_project",
                                    ),
                                    ui.button(
                                        "Import Data",
                                        id="empty-import",
                                        action="file.import",
                                    ),
                                    ui.button(
                                        "Sample Data",
                                        id="empty-sample",
                                        action="data.sample",
                                    ),
                                ],
                                gap=6.0,
                            ),
                        ],
                        title="Figure Canvas",
                    ),
                ],
                id="figure-canvas-host",
                gap=6.0,
            )
        graph = app.state.active_graph
        scene_node = ui.Node(
            "scene2d",
            {
                "id": app._scene.id,
                "scene": app._scene.scene_spec(),
                "width": float(SCENE_WIDTH),
                "height": float(SCENE_HEIGHT),
            },
        )
        meta: list[Any] = []
        if graph is not None:
            meta.append(ui.badge(graph_type_label(graph.graph_type), tone="neutral"))
            meta.append(
                ui.badge(
                    f"{app.state.zoom:.0%} zoom",
                    id="figure-zoom-badge",
                    tone="success" if app.state.zoom == 1.0 else "info",
                )
            )
            meta.append(
                ui.badge(
                    f"{sum(len(layer.plots) for layer in graph.layers)} plot(s)",
                    tone="neutral",
                )
            )
            meta.append(ui.badge(f"{len(graph.layers)} layer(s)", tone="neutral"))
            if graph.show_grid:
                meta.append(ui.badge("Grid", tone="success"))
            if app.state.selection:
                meta.append(
                    ui.badge(f"Selected: {app.state.selection}", tone="warning")
                )
        prefs = app.prefs
        paper_bits = [
            ui.text(
                f"FIGURE {max(1, app.state.active_graph_index + 1)} · PAPER",
                tone="secondary",
            ),
            ui.text(
                f"{float(prefs.get('export_width_mm', 100.0)):g} × "
                f"{float(prefs.get('export_height_mm', 75.0)):g} mm · "
                f"{int(prefs.get('export_dpi', 300))} DPI",
                tone="secondary",
            ),
        ]
        hint_bar = ui.wrap(
            [
                ui.badge("Space", tone="neutral"),
                ui.text("drag to pan", tone="secondary"),
                ui.badge("Scroll", tone="neutral"),
                ui.text("zoom", tone="secondary"),
                ui.badge("F2", tone="neutral"),
                ui.text("edit label", tone="secondary"),
            ],
            id="figure-canvas-hints",
            gap=4.0,
        )
        card_children: list[Any] = []
        if meta:
            card_children.append(ui.wrap(meta, gap=6.0))
        card_children.extend(
            [
                ui.hstack(paper_bits, id="figure-paper-meta", gap=12.0),
                scene_node,
                hint_bar,
            ]
        )
        return ui.vstack(
            [
                ui.hstack(
                    [
                        self.canvas_tabs(),
                        ui.badge(
                            f"{len(app.state.project.graphs)} graph(s)",
                            tone="neutral",
                        ),
                    ],
                    id="figure-canvas-bar",
                    gap=8.0,
                ),
                ui.card(card_children, title=graph.name if graph else "Figure Canvas"),
            ],
            id="figure-canvas-host",
            gap=6.0,
        )

    def inspector_container(self) -> Any:
        app = self.app
        graph = app.state.active_graph
        if not app.inspector_visible:
            return ui.vstack(
                [
                    ui.card(
                        [
                            ui.text("PROPERTIES", tone="secondary"),
                            ui.button(
                                "Show",
                                id="inspector-show",
                                action="ui.toggle_inspector",
                                selected=True,
                            ),
                            ui.text(
                                str(graph.name) if graph is not None else "",
                                tone="secondary",
                            ),
                        ],
                        title=None,
                    )
                ],
                id="inspector-content",
                gap=6.0,
                width=INSPECTOR_RAIL_WIDTH,
            )
        return ui.vstack(
            [
                ui.hstack(
                    [
                        ui.text("Properties", tone="primary"),
                        ui.badge(
                            str(graph.name) if graph is not None else "No graph",
                            tone="neutral",
                        ),
                        ui.button(
                            "Hide",
                            id="inspector-hide",
                            action="ui.toggle_inspector",
                        ),
                    ],
                    id="inspector-header",
                    gap=6.0,
                ),
                self.inspector_node(),
            ],
            id="inspector-content",
            gap=8.0,
            width=INSPECTOR_WIDTH,
        )

    def inspector_node(self) -> Any:
        app = self.app
        graph = app.state.active_graph
        if graph is None:
            return ui.card(
                [
                    ui.text(
                        "No graph selected. Add a graph or open a project with "
                        "figures to inspect and edit it.",
                        tone="secondary",
                    ),
                    ui.button(
                        "Add Graph", id="inspector-add-graph", action="data.add_graph"
                    ),
                ],
                title="Inspector",
            )
        groups = {
            group_id: (title, children)
            for group_id, title, children in self._figure_groups(graph)
        }
        groups.update(
            {
                "selection": ("Selection", self._selection_children(graph)),
                "layers": ("Layers & Plots", self._layers_children(graph)),
                "objects": ("Annotations & Drawings", self._objects_children(graph)),
            }
        )
        ordered_titles = {
            "figure": "Figure",
            "axes": "Axes",
            "selection": "Selection",
            "layers": "Layers & Plots",
            "objects": "Annotations & Drawings",
            "layout": "Layout",
        }
        items = [
            {
                "id": section_id,
                "title": ordered_titles.get(section_id, section_id.title()),
                "children": [ui.vstack(groups[section_id][1], gap=8.0)],
            }
            for section_id in INSPECTOR_SECTION_IDS
            if section_id in groups
        ]
        expanded = [
            section_id
            for section_id in INSPECTOR_SECTION_IDS
            if section_id in app._inspector_expanded
        ]
        return ui.accordion(
            id="inspector-accordion",
            items=items,
            expanded=expanded,
            multiple=True,
            action="ui.inspector_accordion",
        )

    def _figure_groups(self, graph: Any) -> list[tuple[str, str, list[Any]]]:
        app = self.app
        layer = app._selected_layer() or graph.first_layer
        layer_index = graph.layers.index(layer) + 1 if layer in graph.layers else 1
        foreground = self._theme_foreground(graph)
        plot_theme_value = str(getattr(graph, "plot_theme", "") or "")
        journal_value = str(getattr(graph, "journal_preset", "") or "Default")

        figure_fields: list[Any] = [
            _ti("figure-title", "Title", graph.title, "ui.set_graph_title"),
            _sel(
                "figure-type",
                "Type",
                str(graph.graph_type),
                [
                    (gtype.value, GRAPH_TYPE_LABELS[gtype.value])
                    for gtype in GRAPH_TYPES
                ],
                "ui.set_graph_type",
                help="Switch the panel layout without deleting any plots.",
            ),
            _grid(
                [
                    _sel(
                        "figure-journal",
                        "Journal",
                        journal_value,
                        [(name, name) for name in journal_names()],
                        "ui.set_graph_journal",
                    ),
                    _sel(
                        "figure-plot-theme",
                        "Paper",
                        plot_theme_value,
                        [
                            ("", "Light · publication paper"),
                            *((tid, th.label) for tid, th in PLOT_THEMES.items()),
                        ],
                        "ui.set_plot_theme",
                    ),
                ],
                columns=2,
            ),
        ]

        axis_fields: list[Any] = [
            _grid(
                [
                    _ti("figure-xlabel", "X label", layer.x_label, "ui.set_x_label"),
                    _ti("figure-ylabel", "Y label", layer.y_label, "ui.set_y_label"),
                    _sel(
                        "figure-xscale",
                        "X scale",
                        AxisScale(layer.x_scale).value,
                        [("linear", "Linear"), ("log", "Log")],
                        "ui.set_x_scale",
                    ),
                    _sel(
                        "figure-yscale",
                        "Y scale",
                        AxisScale(layer.y_scale).value,
                        [("linear", "Linear"), ("log", "Log")],
                        "ui.set_y_scale",
                    ),
                    _num(
                        "figure-xmin",
                        "X min",
                        layer.x_min,
                        "ui.set_x_min",
                        step=0.1,
                        precision=3,
                        allow_blank=True,
                        placeholder="auto",
                    ),
                    _num(
                        "figure-xmax",
                        "X max",
                        layer.x_max,
                        "ui.set_x_max",
                        step=0.1,
                        precision=3,
                        allow_blank=True,
                        placeholder="auto",
                    ),
                    _num(
                        "figure-ymin",
                        "Y min",
                        layer.y_min,
                        "ui.set_y_min",
                        step=0.1,
                        precision=3,
                        allow_blank=True,
                        placeholder="auto",
                    ),
                    _num(
                        "figure-ymax",
                        "Y max",
                        layer.y_max,
                        "ui.set_y_max",
                        step=0.1,
                        precision=3,
                        allow_blank=True,
                        placeholder="auto",
                    ),
                    _toggle(
                        "figure-legend",
                        "Legend",
                        bool(layer.show_legend),
                        "ui.set_show_legend",
                    ),
                    _toggle(
                        "figure-minor",
                        "Minor ticks",
                        bool(layer.minor_ticks),
                        "ui.set_layer_minor_ticks",
                    ),
                    _toggle(
                        "figure-show-y",
                        "Y axis",
                        bool(layer.show_y_axis),
                        "ui.set_layer_show_y_axis",
                    ),
                ],
                columns=2,
            ),
        ]

        layout_fields: list[Any] = [
            ui.text("Additional figure fields", tone="secondary"),
            _grid(
                [
                    _num(
                        "figure-title-size",
                        "Title size",
                        graph.title_font_size,
                        "ui.set_graph_title_size",
                        minimum=4.0,
                        maximum=200.0,
                        step=0.5,
                        precision=1,
                        unit="pt",
                    ),
                    self._color_field(
                        "figure-title-color",
                        "Title colour",
                        graph.title_color,
                        "ui.set_graph_title_color",
                        "title",
                        fallback=foreground,
                    ),
                    _sel(
                        "graph-select",
                        "Graph",
                        graph.name,
                        [(name, name) for name in app.state.graph_names],
                        "ui.select_graph",
                    ),
                ],
                columns=2,
            ),
            ui.text("Advanced axes", tone="secondary"),
            _grid(
                [
                    _ti(
                        "figure-y2label",
                        "Y2 label",
                        layer.y2_label,
                        "ui.set_y2_label",
                    ),
                    _ti(
                        "figure-zlabel",
                        "Z label",
                        getattr(layer, "z_label", ""),
                        "ui.set_layer_z_label",
                    ),
                    _num(
                        "figure-label-size",
                        "Label font size",
                        layer.label_font_size,
                        "ui.set_layer_font_size",
                        minimum=4.0,
                        maximum=120.0,
                        step=0.5,
                        precision=1,
                        unit="pt",
                    ),
                    self._color_field(
                        "figure-label-color",
                        "Label colour",
                        layer.label_color,
                        "ui.set_layer_font_color",
                        "label",
                        fallback=foreground,
                    ),
                    _sel(
                        "figure-tick-direction",
                        "Tick direction",
                        str(getattr(layer, "tick_direction", "out") or "out"),
                        [
                            (direction, direction.title())
                            for direction in TICK_DIRECTIONS
                        ],
                        "ui.set_layer_tick_direction",
                    ),
                    _sel(
                        "figure-layer-ymode-" + str(layer_index),
                        "Y mode",
                        str(getattr(layer, "y_mode", "absolute") or "absolute"),
                        [("absolute", "Absolute"), ("normalized", "Normalized (0-1)")],
                        "ui.set_layer_y_mode",
                    ),
                ],
                columns=2,
            ),
            ui.text("Panels and layout", tone="secondary"),
            _grid(
                [
                    _num(
                        "figure-grid-rows",
                        "Grid rows",
                        graph.layout_rows,
                        "ui.set_graph_grid_rows",
                        minimum=1,
                        maximum=12,
                        step=1,
                        precision=0,
                    ),
                    _num(
                        "figure-grid-cols",
                        "Grid columns",
                        graph.layout_cols,
                        "ui.set_graph_grid_cols",
                        minimum=1,
                        maximum=12,
                        step=1,
                        precision=0,
                    ),
                    _num(
                        "figure-gap-x",
                        "Panel gap X",
                        graph.panel_gap_x,
                        "ui.set_graph_panel_gap_x",
                        minimum=0.0,
                        maximum=80.0,
                        step=1.0,
                        precision=1,
                        unit="%",
                    ),
                    _num(
                        "figure-gap-y",
                        "Panel gap Y",
                        graph.panel_gap_y,
                        "ui.set_graph_panel_gap_y",
                        minimum=0.0,
                        maximum=80.0,
                        step=1.0,
                        precision=1,
                        unit="%",
                    ),
                    _num(
                        "figure-y-delta",
                        "Y delta",
                        graph.y_delta,
                        "ui.set_graph_y_delta",
                        minimum=-1e6,
                        maximum=1e6,
                        step=0.1,
                        precision=2,
                    ),
                    _num(
                        "figure-stack-offset",
                        "Band pitch",
                        graph.stack_offset,
                        "ui.set_graph_stack_offset",
                        minimum=0.1,
                        maximum=100.0,
                        step=0.1,
                        precision=2,
                    ),
                ],
                columns=2,
            ),
            _ti(
                "figure-layer-name-" + str(layer_index),
                "Layer name",
                layer.name,
                "ui.set_layer_name",
            ),
        ]
        return [
            ("figure", "Figure", figure_fields),
            ("axes", "Axes", axis_fields),
            ("layout", "Layout", layout_fields),
        ]

    def figure_card(self, graph: Any) -> Any:
        children: list[Any] = []
        for index, (_group_id, title, fields) in enumerate(self._figure_groups(graph)):
            if index:
                children.append(ui.divider())
            children.append(ui.text(title, tone="secondary"))
            children.extend(fields)
        return ui.card(children, title=f"Figure - {graph_type_label(graph.graph_type)}")

    def _selection_children(self, graph: Any) -> list[Any]:
        app = self.app
        state = app.state
        selection = state.selection
        if not selection:
            return [
                ui.text(
                    "Click an object on the canvas to select it. "
                    "Double-click text for inline editing; drag to move; "
                    "use the handles to resize.",
                    tone="secondary",
                )
            ]
        layout = app._layout
        element = layout.element(selection) if layout is not None else None
        kind = element.kind if element is not None else selection.split(":", 1)[0]
        children: list[Any] = [
            ui.hstack(
                [
                    ui.badge(kind, tone="info"),
                    ui.text(selection, id="selection-name", tone="secondary"),
                ],
                gap=6.0,
            )
        ]
        target = state.editable_target(selection)
        if target is not None:
            _obj, _attr, text = target
            children.append(
                ui.hstack(
                    [
                        ui.text_input(
                            id="selection-text",
                            label="Text",
                            value=text,
                            commit_action="ui.set_selection_text",
                        ),
                        ui.button("Edit", id="inspector-edit", action="ui.edit_inline"),
                    ],
                    gap=6.0,
                )
            )
        if (
            element is not None
            and getattr(element, "resizable", True)
            and kind in {"annotation", "title", "label", "legend"}
        ):
            children.append(
                _num(
                    "selection-size",
                    "Font size",
                    float(element.font_size),
                    "ui.set_selection_size",
                    minimum=4.0,
                    maximum=200.0,
                    step=0.5,
                    precision=1,
                    unit="pt",
                )
            )
        if kind in {"title", "label"} and element is not None:
            foreground = self._theme_foreground(graph)
            layer = app._selected_layer() or graph.first_layer
            raw_color = graph.title_color if kind == "title" else layer.label_color
            children.append(
                self._color_field(
                    "selection-color",
                    "Colour",
                    raw_color or foreground,
                    "ui.set_selection_color",
                    "selection",
                    fallback=foreground,
                    extra_buttons=[
                        ui.button(
                            "Theme default",
                            id="selection-color-reset",
                            action="ui.set_selection_color",
                        )
                    ],
                )
            )
        if (
            kind == "annotation"
            and element is not None
            and element.annotation_index is not None
        ):
            ann = state.annotation(element.annotation_index)
            if ann is not None:
                children.append(
                    _grid(
                        [
                            _num(
                                "annotation-x",
                                "X (axes fraction)",
                                ann.x,
                                "ui.set_annotation_x",
                                minimum=0.0,
                                maximum=1.0,
                                step=0.01,
                                precision=4,
                            ),
                            _num(
                                "annotation-y",
                                "Y (axes fraction)",
                                ann.y,
                                "ui.set_annotation_y",
                                minimum=0.0,
                                maximum=1.0,
                                step=0.01,
                                precision=4,
                            ),
                            _num(
                                "annotation-size",
                                "Font size",
                                ann.size,
                                "ui.set_annotation_size",
                                minimum=4.0,
                                maximum=200.0,
                                step=0.5,
                                precision=1,
                                unit="pt",
                            ),
                            self._color_field(
                                "annotation-color",
                                "Colour",
                                ann.color,
                                "ui.set_annotation_color",
                                "annotation",
                                fallback=self._theme_foreground(graph),
                            ),
                        ],
                        columns=2,
                    )
                )
                override = state.override(element.id)
                children.append(
                    _grid(
                        [
                            _toggle(
                                "annotation-bold",
                                "Bold",
                                bool(override.get("bold", False)),
                                "ui.set_annotation_bold",
                            ),
                            _toggle(
                                "annotation-leader",
                                "Leader line",
                                bool(override.get("leader", False)),
                                "ui.set_annotation_leader",
                            ),
                        ],
                        columns=2,
                    )
                )
        elif (
            kind == "plot"
            and element is not None
            and element.layer_index is not None
            and element.plot_index is not None
        ):
            layer = graph.layers[element.layer_index]
            if 0 <= element.plot_index < len(layer.plots):
                spec = layer.plots[element.plot_index]
                series = layout.series.get(element.id) if layout is not None else None
                effective_color = (
                    spec.color
                    or (series.color if series is not None else "")
                    or series_color(element.plot_index)
                )
                children.append(
                    ui.vstack(
                        [
                            _sel(
                                "plot-style",
                                "Plot style",
                                str(PlotStyle(spec.style).value),
                                PLOT_STYLE_OPTIONS,
                                "ui.set_plot_style",
                            ),
                            self._color_field(
                                "plot-color",
                                "Colour",
                                effective_color,
                                "ui.set_plot_color",
                                "plot",
                                extra_buttons=[
                                    ui.button(
                                        "Auto palette",
                                        id="plot-color-reset",
                                        action="ui.set_plot_color",
                                    )
                                ],
                            ),
                            _grid(
                                [
                                    _sel(
                                        "plot-line-style",
                                        "Line style",
                                        str(spec.line_style),
                                        [(name, name.title()) for name in LINE_STYLES],
                                        "ui.set_plot_line_style",
                                    ),
                                    _sel(
                                        "plot-symbol",
                                        "Symbol",
                                        str(spec.symbol or ""),
                                        [
                                            (sym, sym if sym else "None")
                                            for sym in SYMBOLS
                                        ],
                                        "ui.set_plot_symbol",
                                    ),
                                    _sel(
                                        "plot-yaxis",
                                        "Y axis",
                                        str(getattr(spec, "y_axis", "left") or "left"),
                                        [
                                            ("left", "Left"),
                                            ("right", "Right (secondary)"),
                                        ],
                                        "ui.set_plot_yaxis",
                                    ),
                                    _sel(
                                        "plot-cmap",
                                        "Colormap",
                                        str(
                                            getattr(spec, "cmap", "viridis")
                                            or "viridis"
                                        ),
                                        CMAP_OPTIONS,
                                        "ui.set_plot_cmap",
                                    ),
                                    _ti(
                                        "plot-legend",
                                        "Legend",
                                        spec.legend,
                                        "ui.set_plot_legend",
                                    ),
                                    _num(
                                        "plot-width",
                                        "Line width",
                                        spec.line_width,
                                        "ui.set_plot_width",
                                        minimum=0.1,
                                        maximum=50.0,
                                        step=0.1,
                                        precision=2,
                                        unit="pt",
                                    ),
                                    _num(
                                        "plot-symbol-size",
                                        "Symbol size",
                                        spec.symbol_size,
                                        "ui.set_plot_symbol_size",
                                        minimum=1.0,
                                        maximum=80.0,
                                        step=0.5,
                                        precision=1,
                                    ),
                                    _ti(
                                        "plot-z",
                                        "Z / colour column",
                                        getattr(spec, "z", ""),
                                        "ui.set_plot_z",
                                        placeholder="blank = none",
                                    ),
                                    _ti(
                                        "plot-yerr",
                                        "Y error column",
                                        spec.yerr or "",
                                        "ui.set_plot_yerr",
                                        placeholder="blank = none",
                                    ),
                                ],
                                columns=2,
                            ),
                        ],
                        gap=8.0,
                    )
                )
        elif kind == "axis" and element is not None and element.layer_index is not None:
            orientation = element.meta.get("orientation", "x")
            layer = graph.layers[element.layer_index]
            scale_value = (
                AxisScale(layer.y_scale).value
                if orientation in ("y", "y2")
                else AxisScale(layer.x_scale).value
            )
            children.append(
                _sel(
                    "axis-scale",
                    "Axis scale",
                    scale_value,
                    [("linear", "Linear"), ("log", "Log")],
                    "ui.set_y_scale"
                    if orientation in ("y", "y2")
                    else "ui.set_x_scale",
                )
            )
        elif (
            kind == "legend" and element is not None and element.layer_index is not None
        ):
            layer = graph.layers[element.layer_index]
            children.append(
                _grid(
                    [
                        _toggle(
                            "legend-visible",
                            "Show legend",
                            bool(layer.show_legend),
                            "ui.set_show_legend",
                        ),
                        _num(
                            "legend-size",
                            "Legend font size",
                            float(element.font_size),
                            "ui.set_selection_size",
                            minimum=4.0,
                            maximum=120.0,
                            step=0.5,
                            precision=1,
                            unit="pt",
                        ),
                    ],
                    columns=2,
                )
            )
        elif (
            kind == "refline"
            and element is not None
            and element.layer_index is not None
            and element.ref_index is not None
        ):
            found = state.reference_line(element.layer_index, element.ref_index)
            if found is not None:
                _layer, ref = found
                children.append(
                    _grid(
                        [
                            _sel(
                                "refline-orientation",
                                "Orientation",
                                ref.orientation,
                                [("h", "Horizontal"), ("v", "Vertical")],
                                "ui.set_refline_orientation",
                            ),
                            _num(
                                "refline-position",
                                "Position",
                                ref.position,
                                "ui.set_refline_position",
                                step=0.1,
                                precision=3,
                            ),
                            self._color_field(
                                "refline-color",
                                "Colour",
                                ref.color,
                                "ui.set_refline_color",
                                "refline",
                                fallback=self._theme_foreground(graph),
                            ),
                            _num(
                                "refline-width",
                                "Line width",
                                ref.width,
                                "ui.set_refline_width",
                                minimum=0.5,
                                maximum=50.0,
                                step=0.1,
                                precision=2,
                                unit="pt",
                            ),
                            _ti(
                                "refline-label",
                                "Label",
                                ref.label,
                                "ui.set_refline_label",
                            ),
                            _sel(
                                "refline-style",
                                "Line style",
                                ref.line_style,
                                [(name, name.title()) for name in LINE_STYLES],
                                "ui.set_refline_style",
                            ),
                        ],
                        columns=2,
                    )
                )
        elif kind == "drawing" and element is not None:
            shape_id = element.meta.get("shape_id") or element.id.split(":", 1)[-1]
            shape = state.drawing(str(shape_id)) if shape_id else None
            if shape is not None:
                drawing_fields: list[Any] = [
                    ui.text(
                        f"Drawing: {shape.kind.value}",
                        id="drawing-kind",
                        tone="secondary",
                    )
                ]
                if str(getattr(shape.kind, "value", "")) == "text":
                    drawing_fields.append(
                        _ti("drawing-text", "Text", shape.text, "ui.set_drawing_text")
                    )
                drawing_fields.append(
                    _grid(
                        [
                            self._color_field(
                                "drawing-color",
                                "Colour",
                                shape.color,
                                "ui.set_drawing_color",
                                "drawing",
                                fallback=self._theme_foreground(graph),
                            ),
                            _num(
                                "drawing-width",
                                "Line width",
                                shape.line_width,
                                "ui.set_drawing_width",
                                minimum=0.5,
                                maximum=50.0,
                                step=0.1,
                                precision=2,
                                unit="pt",
                            ),
                        ],
                        columns=2,
                    )
                )
                children.append(ui.vstack(drawing_fields, gap=8.0))
        if kind in {"annotation", "refline", "plot", "drawing"}:
            children.append(
                ui.button("Delete Selected", id="inspector-delete", action="ui.delete")
            )
        return children

    def selection_card(self, graph: Any) -> Any:
        return ui.card(self._selection_children(graph), title="Selection")

    def _layers_children(self, graph: Any) -> list[Any]:
        app = self.app
        state = app.state
        rows: list[Any] = []
        for layer_index, layer in enumerate(graph.layers):
            selected_layer = (
                state.selected_layer_index() == layer_index
                and state.selection is not None
            )
            rows.append(
                ui.hstack(
                    [
                        ui.text(
                            f"Layer {layer_index + 1}: {layer.name} "
                            f"({len(layer.plots)} plots)",
                            tone="primary" if selected_layer else "secondary",
                        ),
                        ui.button(
                            "Select",
                            id=f"layer-btn-{layer_index}",
                            action=f"ui.select_layer:{layer_index}",
                            selected=selected_layer,
                        ),
                        ui.button(
                            "Remove",
                            id=f"layer-remove-{layer_index}",
                            action=f"ui.remove_layer:{layer_index}",
                            disabled=len(graph.layers) <= 1,
                        ),
                    ],
                    gap=6.0,
                )
            )
            for plot_index, spec in enumerate(layer.plots):
                selected = state.selection == f"plot:{layer_index}:{plot_index}"
                label = (
                    f"{plot_index + 1}. {spec.legend or spec.y} vs {spec.x} "
                    f"({PlotStyle(spec.style).value})"
                )
                rows.append(
                    ui.hstack(
                        [
                            ui.button(
                                label,
                                id=f"plot-btn-{layer_index}-{plot_index}",
                                action=f"ui.select_plot:{layer_index}:{plot_index}",
                                selected=selected,
                            ),
                            ui.button(
                                "Remove",
                                id=f"plot-remove-{layer_index}-{plot_index}",
                                action=f"ui.remove_plot:{layer_index}:{plot_index}",
                            ),
                        ],
                        gap=6.0,
                    )
                )
        controls = ui.wrap(
            [
                ui.button(
                    "+ Add plot or layer",
                    id="add-plot-dialog",
                    action="graph.add_plot_dialog",
                ),
                ui.button(
                    "Add layer",
                    id="add-layer",
                    action="ui.add_layer",
                ),
            ],
            gap=6.0,
        )
        children: list[Any] = [
            ui.vstack(rows, gap=4.0)
            if rows
            else ui.text("This graph has no layers.", tone="secondary"),
            ui.divider(),
            controls,
        ]
        return children

    def layers_card(self, graph: Any) -> Any:
        return ui.card(self._layers_children(graph), title="Layers and Plots")

    def _objects_children(self, graph: Any) -> list[Any]:
        app = self.app
        state = app.state
        rows: list[Any] = []
        for index, annotation in enumerate(graph.annotations):
            selected = state.selection == f"annotation:{index}"
            text = annotation.text.replace("\n", " ")
            if len(text) > 32:
                text = text[:31] + "..."
            rows.append(
                ui.button(
                    f"Annotation {index + 1}: {text}",
                    id=f"annotation-btn-{index}",
                    action=f"ui.select_element:annotation:{index}",
                    selected=selected,
                )
            )
        for layer_index, layer in enumerate(graph.layers):
            for ref_index, ref in enumerate(layer.ref_lines):
                selected = state.selection == f"refline:{layer_index}:{ref_index}"
                label = f"{ref.orientation.upper()}-line L{layer_index + 1}: {ref.position:g}"
                if ref.label:
                    label += f" ({ref.label})"
                rows.append(
                    ui.button(
                        label,
                        id=f"refline-btn-{layer_index}-{ref_index}",
                        action=f"ui.select_element:refline:{layer_index}:{ref_index}",
                        selected=selected,
                    )
                )
        for shape in state.drawings():
            selected = state.selection == f"drawing:{shape.id}"
            rows.append(
                ui.button(
                    f"{shape.kind.value.title()}: {shape.text or shape.id}",
                    id=f"drawing-btn-{shape.id}",
                    action=f"ui.select_element:drawing:{shape.id}",
                    selected=selected,
                )
            )
        tools = ui.wrap(
            [
                ui.button("Annotate", id="obj-annotate", action="ui.add_annotation"),
                ui.button("H-Line", id="obj-hline", action="ui.add_hline"),
                ui.button("V-Line", id="obj-vline", action="ui.add_vline"),
                ui.button("Trend", id="obj-trend", action="ui.draw.trendline"),
                ui.button("Box", id="obj-box", action="ui.draw.rectangle"),
                ui.button("Ellipse", id="obj-ellipse", action="ui.draw.ellipse"),
                ui.button("Text", id="obj-text", action="ui.draw.text"),
                ui.button("Arrow", id="obj-arrow", action="ui.draw.arrow"),
            ],
            gap=4.0,
        )
        return [
            ui.vstack(rows, gap=4.0)
            if rows
            else ui.text(
                "No annotations, reference lines or drawings yet.",
                tone="secondary",
            ),
            ui.divider(),
            ui.text("Add objects", tone="secondary"),
            tools,
        ]

    def objects_card(self, graph: Any) -> Any:
        return ui.card(
            self._objects_children(graph),
            title="Annotations and Drawing Tools",
        )

    # -- worksheet workspace ------------------------------------------------
    @staticmethod
    def _column_letter(index: int) -> str:
        text = ""
        value = int(index) + 1
        while value > 0:
            value, rem = divmod(value - 1, 26)
            text = chr(ord("A") + rem) + text
        return text or "A"

    def _worksheet_cell_ref(self) -> str:
        view = self.app._worksheet_view
        if view is None or view.selected_cell is None:
            return "—"
        row, col = view.selected_cell
        return f"{self._column_letter(col)}{int(row) + 1}"

    def formula_input(self) -> Any:
        app = self.app
        view = app._worksheet_view
        cell_ref = self._worksheet_cell_ref()
        value_text = app._worksheet_formula_text()
        computed = ""
        if view is not None and view.selected_cell is not None:
            row, col = view.selected_cell
            try:
                computed = view.display_text(int(row), int(col))
            except Exception:  # noqa: BLE001
                computed = ""
        return ui.hstack(
            [
                ui.badge(cell_ref, id="ws-cell-ref", tone="info"),
                ui.badge("fx", tone="success"),
                ui.text_input(
                    id="ws-formula",
                    label=None,
                    value=value_text,
                    placeholder="Value of the selected cell",
                    commit_action="ui.ws_formula_commit",
                    help="Edit the active cell value and press Enter to commit.",
                    width=560.0,
                ),
                ui.badge(f"value  {computed}", id="ws-formula-value", tone="neutral"),
            ],
            gap=6.0,
        )

    def worksheet_context_bar(self) -> Any:
        app = self.app
        sheet = app._current_sheet()
        if sheet is None:
            return ui.text(
                "No worksheet selected", tone="secondary", id="ws-context-bar"
            )
        source = app._sheet_source(sheet)
        book_name = source.split("/", 1)[0] if "/" in source else ""
        numeric = sum(1 for column in sheet.columns if column.is_numeric)
        formulas = sum(1 for column in sheet.columns if column.formula)
        linked = any(
            plot.source == source
            for graph in app.state.project.graphs
            for layer in graph.layers
            for plot in layer.plots
        )
        return ui.wrap(
            [
                ui.badge(f"{book_name}  ›  {sheet.name}", tone="info"),
                ui.badge(f"{numeric} numeric · {formulas} formula", tone="neutral"),
                ui.badge(f"{sheet.num_rows} rows", tone="neutral"),
                ui.badge(
                    "Linked brushing on" if linked else "Linked brushing off",
                    tone="success" if linked else "neutral",
                ),
                ui.badge(
                    f"{sheet.num_columns} cols × {sheet.num_rows} rows",
                    tone="neutral",
                ),
            ],
            id="ws-context-bar",
            gap=6.0,
        )

    def worksheet_sheet_tabs(self) -> Any:
        app = self.app
        tabs: list[Any] = []
        for book in app.state.project.workbooks:
            for sheet in book.sheets:
                source = f"{book.name}/{sheet.name}"
                active = source == app.state.active_sheet
                tabs.append(
                    ui.button(
                        f"{'● ' if active else ''}{sheet.name}",
                        id=f"ws-sheet-tab-{source.replace('/', '-')}",
                        action=f"ui.select_sheet_tab:{source}",
                        selected=active,
                    )
                )
        tabs.append(ui.button("+", id="ws-add-sheet-tab", action="data.add_worksheet"))
        return ui.hstack(tabs, id="ws-sheet-tabs", gap=4.0)

    def worksheet_root(self) -> Any:
        app = self.app
        sheet_options = app._sheet_options()
        sheet_source = app.state.active_sheet or app._first_sheet_source()
        sheet_bar = ui.card(
            [
                ui.hstack(
                    [
                        _sel(
                            "ws-sheet-select",
                            "Worksheet",
                            sheet_source,
                            sheet_options,
                            "ui.select_sheet",
                            width=190.0,
                        ),
                        self.formula_input(),
                    ],
                    gap=8.0,
                )
            ],
            title=None,
            id="ws-sheet-bar",
        )
        return ui.vstack(
            [
                self.menubar("worksheet"),
                self.active_menu_panel("worksheet"),
                self.toolbar("worksheet"),
                self.palette_container("worksheet"),
                self.dialog_slot("worksheet"),
                self.worksheet_context_bar(),
                sheet_bar,
                ui.hstack(
                    [self.worksheet_canvas_host(), self.worksheet_side()],
                    id="worksheet-workspace",
                    gap=12.0,
                ),
                self.status_bar("worksheet"),
            ],
            gap=8.0,
            id=SECTION_ROOT_ID["worksheet"],
        )

    def worksheet_canvas_host(self) -> Any:
        app = self.app
        sheet = app._current_sheet()
        if app._worksheet_scene is None or sheet is None:
            return ui.vstack(
                [
                    ui.card(
                        [
                            ui.empty_state(
                                "No worksheet data",
                                description="Add a workbook or import data to edit it here.",
                                action=ui.button(
                                    "Add Workbook",
                                    id="ws-empty-add-workbook",
                                    action="data.add_workbook",
                                ),
                            ),
                            ui.hstack(
                                [
                                    ui.button(
                                        "Add Worksheet",
                                        id="ws-empty-add-sheet",
                                        action="data.add_worksheet",
                                    ),
                                    ui.button(
                                        "Import Data",
                                        id="ws-empty-import",
                                        action="file.import",
                                    ),
                                    ui.button(
                                        "Sample Data",
                                        id="ws-empty-sample",
                                        action="data.sample",
                                    ),
                                ],
                                gap=6.0,
                            ),
                        ],
                        title="Worksheet Grid",
                    ),
                    self.worksheet_sheet_tabs(),
                ],
                id="worksheet-canvas-host",
                gap=6.0,
            )
        view = app._worksheet_view
        cell = view.selected_cell if view is not None else None
        cell_label = self._worksheet_cell_ref()
        cell_value = ""
        if cell is not None and view is not None:
            try:
                cell_value = view.display_text(cell[0], cell[1])
            except Exception:  # noqa: BLE001
                cell_value = ""
        hint = ui.wrap(
            [
                ui.badge(f"Cell {cell_label}  ·  {cell_value}", tone="info"),
                ui.badge(
                    f"{sheet.num_columns} cols × {sheet.num_rows} rows", tone="neutral"
                ),
                ui.text(
                    "Shift-click for ranges · ⌘C copy · ⌘V paste · Del clear",
                    tone="secondary",
                ),
            ],
            id="ws-grid-hint",
            gap=6.0,
        )
        scene_node = ui.Node(
            "scene2d",
            {
                "id": app._worksheet_scene.id,
                "scene": app._worksheet_scene.scene_spec(),
                "width": float(WORKSHEET_WIDTH),
                "height": float(WORKSHEET_HEIGHT),
            },
        )
        return ui.vstack(
            [
                hint,
                ui.card([scene_node], title=f"{sheet.name} · Sheet grid"),
                ui.hstack(
                    [
                        self.worksheet_sheet_tabs(),
                        ui.text(f"Cell {cell_label} · {cell_value}", tone="secondary"),
                    ],
                    id="ws-sheet-footer",
                    gap=8.0,
                ),
            ],
            id="worksheet-canvas-host",
            gap=6.0,
        )

    def _column_summary_nodes(self, column: Any) -> list[Any]:
        import math

        try:
            values = [float(value) for value in column.values]
            values = [value for value in values if math.isfinite(value)]
        except Exception:  # noqa: BLE001
            values = []
        if not values:
            return [ui.text("No numeric values in this column.", tone="secondary")]
        mean = sum(values) / len(values)
        variance = (
            sum((value - mean) ** 2 for value in values) / len(values)
            if len(values) > 1
            else 0.0
        )
        return [
            ui.grid(
                [
                    ui.metric("MIN", f"{min(values):.4f}"),
                    ui.metric("MAX", f"{max(values):.4f}"),
                    ui.metric("MEAN", f"{mean:.4f}"),
                    ui.metric("STD DEV", f"{math.sqrt(variance):.4f}"),
                ],
                columns=2,
                gap=6.0,
            )
        ]

    def worksheet_side(self) -> Any:
        app = self.app
        sheet = app._current_sheet()
        if sheet is None:
            return ui.vstack(
                [
                    ui.card(
                        [
                            ui.empty_state(
                                "No worksheet selected",
                                description="Add a workbook and worksheet, or import a data file to start editing.",
                            )
                        ],
                        title="Column properties",
                        width=INSPECTOR_WIDTH,
                    )
                ],
                id="worksheet-side",
                gap=10.0,
                width=INSPECTOR_WIDTH,
            )
        column_index = app._selected_column_index()
        column = (
            sheet.columns[column_index]
            if column_index is not None and 0 <= column_index < len(sheet.columns)
            else None
        )
        children: list[Any] = []
        if column is not None:
            letter = self._column_letter(column_index)
            children.extend(
                [
                    ui.hstack(
                        [
                            ui.text("Column properties", tone="primary"),
                            ui.badge(
                                f"{letter} · {column.name.upper()}",
                                id="ws-col-badge",
                                tone="success",
                            ),
                            ui.badge(sheet.name, tone="neutral"),
                        ],
                        gap=6.0,
                    ),
                    ui.text("COLUMN", tone="secondary"),
                    _grid(
                        [
                            _ti(
                                "ws-col-name", "Name", column.name, "ui.set_column_name"
                            ),
                            _sel(
                                "ws-col-type",
                                "Type",
                                column.col_type.value,
                                COLUMN_TYPE_OPTIONS,
                                "ui.set_column_type",
                            ),
                            _ti(
                                "ws-col-units",
                                "Units",
                                column.units,
                                "ui.set_column_units",
                            ),
                            _num(
                                "ws-col-decimals",
                                "Decimals",
                                column.decimal,
                                "ui.set_column_decimals",
                                minimum=0,
                                maximum=12,
                                step=1,
                                precision=0,
                                allow_blank=True,
                                placeholder="auto",
                                unit="dp",
                            ),
                        ],
                        columns=2,
                    ),
                    _ti(
                        "ws-col-comment",
                        "Comment",
                        column.comment,
                        "ui.set_column_comment",
                    ),
                    ui.divider(),
                    ui.text("FORMULA", tone="secondary"),
                    _ti(
                        "ws-col-formula",
                        "Formula",
                        column.formula,
                        "ui.set_column_formula",
                        placeholder="e.g. 0.9*exp(-0.25*X)*sin(2.2*X+0.3)",
                    ),
                    ui.text(
                        f"Sandboxed NumPy · broadcasts over 1:{sheet.num_rows}",
                        tone="secondary",
                    ),
                    ui.hstack(
                        [
                            ui.button(
                                "Preview",
                                id="ws-formula-preview",
                                action="ui.ws_formula_dialog",
                            ),
                            ui.button(
                                "Apply formula…",
                                id="ws-formula-apply",
                                action="ui.ws_formula_dialog",
                                selected=True,
                            ),
                        ],
                        gap=6.0,
                    ),
                    ui.divider(),
                    ui.text("FILL VALUES", tone="secondary"),
                    _grid(
                        [
                            _num(
                                "ws-fill-start",
                                "Start",
                                app.dialog_data.get("start", 0),
                                "ui.ws_fill_field:start",
                                step=1.0,
                                precision=4,
                            ),
                            _num(
                                "ws-fill-stop",
                                "Stop",
                                app.dialog_data.get("stop", 10),
                                "ui.ws_fill_field:stop",
                                step=1.0,
                                precision=4,
                            ),
                            _num(
                                "ws-fill-step",
                                "Step",
                                app.dialog_data.get("step", 1),
                                "ui.ws_fill_field:step",
                                step=1.0,
                                precision=4,
                            ),
                            _ti(
                                "ws-fill-expr",
                                "Expression of x",
                                app.dialog_data.get("expr", "x"),
                                "ui.ws_fill_field:expr",
                            ),
                        ],
                        columns=2,
                    ),
                    ui.hstack(
                        [
                            ui.button(
                                "Fill column",
                                id="ws-fill-apply",
                                action="ui.ws_fill_apply",
                            ),
                            ui.button(
                                "Fill column…",
                                id="ws-fill-dialog",
                                action="ui.ws_fill_dialog",
                            ),
                        ],
                        gap=6.0,
                    ),
                    ui.divider(),
                    ui.text("COLUMN ACTIONS", tone="secondary"),
                    _grid(
                        [
                            ui.button(
                                "← Insert left",
                                id="ws-col-left",
                                action="data.insert_column_left",
                            ),
                            ui.button(
                                "Insert right →",
                                id="ws-col-right",
                                action="data.insert_column_right",
                            ),
                            ui.button(
                                "Move left",
                                id="ws-col-move-left",
                                action="ui.move_column_left",
                            ),
                            ui.button(
                                "Move right",
                                id="ws-col-move-right",
                                action="ui.move_column_right",
                            ),
                        ],
                        columns=2,
                    ),
                    ui.hstack(
                        [
                            ui.button(
                                "Plot column",
                                id="ws-side-plot",
                                action="ui.plot_selected_column",
                            ),
                            ui.button(
                                "Delete column",
                                id="ws-col-delete",
                                action="data.delete_columns",
                                selected=False,
                            ),
                        ],
                        gap=6.0,
                    ),
                    ui.divider(),
                    ui.text("SUMMARY", tone="secondary"),
                    *self._column_summary_nodes(column),
                ]
            )
        else:
            children.extend(
                [
                    ui.text(
                        "Select a cell or column header to edit column metadata.",
                        tone="secondary",
                    ),
                    ui.button(
                        "Add Column", id="ws-side-add-col", action="data.add_column"
                    ),
                ]
            )
        children.extend(
            [
                ui.divider(),
                ui.text("ROWS & CELLS", tone="secondary"),
                ui.wrap(
                    [
                        ui.button(
                            "Insert above", id="ws-row-above", action="data.insert_row"
                        ),
                        ui.button(
                            "Insert below",
                            id="ws-row-below",
                            action="data.insert_row_below",
                        ),
                        ui.button(
                            "Delete row", id="ws-row-delete", action="data.delete_rows"
                        ),
                        ui.button(
                            "Append row", id="ws-row-append", action="data.add_row"
                        ),
                    ],
                    gap=4.0,
                ),
                ui.wrap(
                    [
                        ui.button("Copy", id="ws-copy", action="ui.ws_copy"),
                        ui.button("Cut", id="ws-cut", action="ui.ws_cut"),
                        ui.button("Paste", id="ws-paste", action="ui.ws_paste"),
                        ui.button("Clear", id="ws-clear", action="ui.ws_clear"),
                    ],
                    gap=4.0,
                ),
            ]
        )
        return ui.vstack(
            [ui.card(children, title="Column properties")],
            id="worksheet-side",
            gap=10.0,
            width=INSPECTOR_WIDTH,
        )

    # -- explorer workspace -------------------------------------------------
    def _explorer_metric_items(
        self, kind: str, obj: Any, meta: dict[str, Any]
    ) -> list[Any]:
        app = self.app
        project = app.state.project
        if kind == "sheet":
            formulas = sum(1 for column in obj.columns if column.formula)
            numeric = sum(1 for column in obj.columns if column.is_numeric)
            return [
                ui.metric("ROWS", f"{obj.num_rows}"),
                ui.metric("COLUMNS", f"{obj.num_columns}"),
                ui.metric("NUMERIC", f"{numeric}"),
                ui.metric("FORMULAS", f"{formulas}"),
            ]
        if kind == "workbook":
            sheets = obj.sheets
            return [
                ui.metric("WORKSHEETS", len(sheets)),
                ui.metric("ROWS", sum(sheet.num_rows for sheet in sheets)),
                ui.metric("COLUMNS", sum(sheet.num_columns for sheet in sheets)),
                ui.metric(
                    "FORMULAS",
                    sum(
                        1
                        for sheet in sheets
                        for column in sheet.columns
                        if column.formula
                    ),
                ),
            ]
        if kind == "graph":
            return [
                ui.metric("LAYERS", obj.num_layers),
                ui.metric("PLOTS", sum(len(layer.plots) for layer in obj.layers)),
                ui.metric("ANNOTATIONS", len(obj.annotations)),
                ui.metric(
                    "REF LINES", sum(len(layer.ref_lines) for layer in obj.layers)
                ),
            ]
        if kind == "column":
            return [
                ui.metric("VALUES", len(obj)),
                ui.metric("UNITS", obj.units or "—"),
                ui.metric("TYPE", obj.col_type.value),
                ui.metric("DECIMALS", "auto" if obj.decimal is None else obj.decimal),
            ]
        return [
            ui.metric("GRAPHS", len(project.graphs)),
            ui.metric("WORKBOOKS", len(project.workbooks)),
            ui.metric("SHEETS", sum(len(book.sheets) for book in project.workbooks)),
            ui.metric(
                "COLUMNS",
                sum(
                    len(sheet.columns)
                    for book in project.workbooks
                    for sheet in book.sheets
                ),
            ),
        ]

    def _explorer_detail_card(self) -> Any:
        app = self.app
        kind, obj, meta = app._explorer_selection_object()
        if obj is None:
            return ui.card(
                [
                    ui.empty_state(
                        "Nothing selected",
                        description="Select a graph, workbook, worksheet or column in the project tree.",
                    )
                ],
                title="Object",
            )
        name = getattr(obj, "name", app.state.project.name)
        children: list[Any] = [
            ui.hstack(
                [
                    ui.badge(kind.upper(), tone="success"),
                    ui.text(str(name), id="explorer-object-name", tone="primary"),
                ],
                gap=6.0,
            )
        ]
        if kind == "sheet":
            source = str(meta.get("source", ""))
            children.append(
                ui.text(
                    f"Worksheet · {source} · {obj.num_rows} rows × {obj.num_columns} columns",
                    tone="secondary",
                )
            )
        elif kind == "graph":
            children.append(
                ui.text(
                    f"Figure · {graph_type_label(obj.graph_type)} · title {obj.title or '(none)'}",
                    tone="secondary",
                )
            )
        elif kind == "column":
            source = str(meta.get("source", ""))
            children.append(
                ui.text(
                    f"Column in {source} · {obj.col_type.value} · {len(obj)} values"
                    + (f" · {obj.units}" if obj.units else ""),
                    tone="secondary",
                )
            )
        elif kind == "workbook":
            children.append(
                ui.text(
                    f"Workbook · {obj.num_sheets} worksheet(s)",
                    tone="secondary",
                )
            )
        else:
            children.append(
                ui.text(
                    str(app.state.project_path or "Unsaved project"),
                    tone="secondary",
                )
            )
        children.append(ui.wrap(self._explorer_metric_items(kind, obj, meta), gap=8.0))
        if kind == "sheet" and obj.columns:
            children.append(ui.text("COLUMNS", tone="secondary"))
            rows = []
            for col_index, column in enumerate(obj.columns):
                rows.append(
                    [
                        self._column_letter(col_index),
                        column.name,
                        column.col_type.value,
                        column.units or "—",
                        str(len(column)),
                        "Formula column" if column.formula else "Worksheet data",
                    ]
                )
            children.append(
                ui.table(
                    headers=["#", "NAME", "ROLE", "UNITS", "VALUES", "SOURCE"],
                    rows=rows,
                    id="explorer-columns-table",
                )
            )
            children.append(
                ui.hstack(
                    [
                        ui.button(
                            "Open in Worksheet",
                            id="explorer-detail-open-ws",
                            action="select:worksheet",
                            selected=True,
                        ),
                        ui.button(
                            "Plot",
                            id="explorer-detail-plot",
                            action="ui.plot_selected_column",
                            disabled=not obj.columns,
                        ),
                        ui.button(
                            "Rename",
                            id="explorer-detail-rename",
                            action="ui.explorer_rename_dialog",
                        ),
                    ],
                    gap=6.0,
                )
            )
        elif kind == "graph":
            plots = [
                (layer_index, plot_index, spec)
                for layer_index, layer in enumerate(obj.layers)
                for plot_index, spec in enumerate(layer.plots)
            ]
            children.append(ui.text("PLOTS", tone="secondary"))
            rows = [
                [
                    str(layer_index + 1),
                    spec.legend or spec.y,
                    f"{spec.y} vs {spec.x}",
                    PlotStyle(spec.style).value,
                    spec.source,
                ]
                for layer_index, plot_index, spec in plots
            ]
            if rows:
                children.append(
                    ui.table(
                        headers=["LAYER", "PLOT", "COLUMNS", "STYLE", "SOURCE"],
                        rows=rows,
                        id="explorer-plots-table",
                    )
                )
            else:
                children.append(ui.text("No plots yet.", tone="secondary"))
            children.append(
                ui.hstack(
                    [
                        ui.button(
                            "Open in Figure",
                            id="explorer-detail-open-fig",
                            action="select:figure",
                            selected=True,
                        ),
                        ui.button(
                            "Rename",
                            id="explorer-detail-rename",
                            action="ui.explorer_rename_dialog",
                        ),
                    ],
                    gap=6.0,
                )
            )
        elif kind == "workbook":
            children.append(ui.text("WORKSHEETS", tone="secondary"))
            rows = [
                [
                    sheet.name,
                    str(sheet.num_rows),
                    str(sheet.num_columns),
                    "Formula" if any(c.formula for c in sheet.columns) else "Data",
                ]
                for sheet in obj.sheets
            ]
            if rows:
                children.append(
                    ui.table(
                        headers=["SHEET", "ROWS", "COLS", "KIND"],
                        rows=rows,
                        id="explorer-sheets-table",
                    )
                )
        elif kind == "column":
            sheet = meta.get("sheet")
            if sheet is not None:
                children.append(
                    ui.hstack(
                        [
                            ui.button(
                                "Open in Worksheet",
                                id="explorer-col-open-ws",
                                action="select:worksheet",
                            ),
                            ui.button(
                                "Plot column",
                                id="explorer-col-plot",
                                action="ui.plot_selected_column",
                                selected=True,
                            ),
                            ui.button(
                                "Rename",
                                id="explorer-col-rename",
                                action="ui.explorer_rename_dialog",
                            ),
                            ui.button(
                                "Delete…",
                                id="explorer-col-delete",
                                action="ui.explorer_delete",
                            ),
                        ],
                        gap=6.0,
                    )
                )
        else:
            children.append(
                ui.wrap(
                    [
                        ui.button(
                            "New Workbook",
                            id="explorer-project-new-book",
                            action="data.add_workbook",
                        ),
                        ui.button(
                            "New Graph",
                            id="explorer-project-new-graph",
                            action="data.add_graph",
                        ),
                        ui.button(
                            "Versions",
                            id="explorer-project-versions",
                            action="view.versions",
                        ),
                    ],
                    gap=6.0,
                )
            )
        if kind in {"sheet", "graph", "workbook", "column"}:
            children.append(
                ui.wrap(
                    [
                        ui.button(
                            "Rename",
                            id="explorer-quick-rename",
                            action="ui.explorer_rename_dialog",
                        ),
                        ui.button(
                            "Duplicate",
                            id="explorer-quick-duplicate",
                            action="ui.explorer_duplicate",
                            disabled=kind == "column",
                        ),
                        ui.button(
                            "Delete…",
                            id="explorer-quick-delete",
                            action="ui.explorer_delete",
                        ),
                    ],
                    gap=6.0,
                )
            )
        return ui.card(children, title=f"{name}", width=540.0)

    def explorer_root(self) -> Any:
        app = self.app
        project = app.state.project
        items = app._explorer_items()
        query = str(getattr(app, "explorer_filter", "") or "").strip().casefold()
        if query:
            items = [
                item
                for item in items
                if query
                in f"{item.get('label', '')} {item.get('description', '')}".casefold()
            ]
        if not items:
            tree_items: Any = ui.empty_state(
                "No matching objects",
                description="Clear the filter to see the whole project tree.",
            )
        else:
            tree_items = ui.list_view(
                items,
                id="explorer-tree",
                selected=app.explorer_selected,
                select_action="ui.explorer_select",
            )
        filter_input = ui.hstack(
            [
                ui.text_input(
                    id="explorer-filter",
                    label="Filter project",
                    value=str(getattr(app, "explorer_filter", "") or ""),
                    placeholder="Filter graphs, sheets, columns…",
                    action="ui.explorer_filter",
                    width=160.0,
                ),
                ui.button(
                    "Clear",
                    id="explorer-filter-clear",
                    action="ui.explorer_filter_clear",
                    disabled=not query,
                ),
            ],
            gap=6.0,
        )
        tree = ui.card(
            [
                filter_input,
                ui.text(
                    f"Project tree · {len(project.graphs)} graphs · "
                    f"{len(project.workbooks)} workbooks",
                    tone="secondary",
                ),
                tree_items,
            ],
            title="Project tree",
            width=300.0,
        )
        detail = self._explorer_detail_card()
        properties = ui.card(
            app._explorer_property_nodes(),
            title="Object properties",
            width=INSPECTOR_WIDTH,
        )
        recent = app.recent_projects()
        recent_nodes: list[Any] = []
        for index, path in enumerate(recent):
            current = bool(app.state.project_path and path == app.state.project_path)
            row = [
                ui.button(
                    app._recent_label(path),
                    id=f"exp-recent-{index}",
                    action=f"file.open_recent:{index}",
                ),
                ui.text(path, tone="secondary"),
            ]
            if current:
                row.append(ui.badge("OPEN", tone="success"))
            recent_nodes.append(ui.hstack(row, gap=6.0))
        if not recent_nodes:
            recent_nodes.append(
                ui.empty_state(
                    "No recent projects",
                    description="Open a saved .rsproj project and it will appear here for quick access.",
                    action=ui.button(
                        "Open Project", id="exp-empty-open", action="ui.open_project"
                    ),
                )
            )
        recent_card = ui.card(
            [
                ui.hstack(
                    [
                        ui.text(
                            f"Recent projects · {len(recent)} saved",
                            tone="secondary",
                        ),
                        ui.button(
                            "Clear",
                            id="exp-recent-clear",
                            action="ui.explorer_clear_recent",
                            disabled=not recent,
                        ),
                    ],
                    gap=6.0,
                ),
                *recent_nodes,
                ui.text(
                    "Projects reopen with graphs, sheets, scripts and versions intact.",
                    tone="secondary",
                ),
            ],
            title="Recent projects",
        )
        if app._live_feeds:
            live_entries = [
                {
                    "label": task["source"].path.name,
                    "value": f"{task['sheet'].name} · +{task['appended']} rows",
                }
                for task in app._live_feeds
            ]
            live_card = ui.card(
                [
                    ui.hstack(
                        [
                            ui.spinner("Tailing"),
                            ui.badge(f"LIVE · {len(app._live_feeds)}", tone="warning"),
                        ],
                        gap=6.0,
                    ),
                    ui.metadata_list(entries=live_entries, id="explorer-live-feeds"),
                ],
                title="Live feed",
            )
        else:
            live_card = ui.card(
                [
                    ui.text(
                        "No live feeds running. Tail a CSV or delimited file into a worksheet.",
                        tone="secondary",
                    ),
                    ui.button(
                        "Connect live data…",
                        id="explorer-live-connect",
                        action="tools.live",
                    ),
                ],
                title="Live feed",
            )
        middle = ui.vstack([detail, live_card, recent_card], gap=8.0, width=540.0)
        heading = ui.section_header(
            "Explorer",
            "Project structure, objects and recent work.",
        )
        badges = ui.wrap(
            [
                ui.badge(f"{len(project.graphs)} graphs", tone="neutral"),
                ui.badge(f"{len(project.workbooks)} workbooks", tone="neutral"),
                ui.badge(
                    f"{sum(len(book.sheets) for book in project.workbooks)} sheets",
                    tone="neutral",
                ),
                ui.badge(
                    f"Object selected · {self._explorer_selected_label()}",
                    tone="success",
                ),
            ],
            gap=6.0,
        )
        return ui.vstack(
            [
                self.menubar("explorer"),
                self.active_menu_panel("explorer"),
                self.toolbar("explorer"),
                self.palette_container("explorer"),
                self.dialog_slot("explorer"),
                heading,
                badges,
                ui.hstack([tree, middle, properties], id="explorer-main", gap=10.0),
                self.status_bar("explorer"),
            ],
            gap=8.0,
            id=SECTION_ROOT_ID["explorer"],
        )

    def _explorer_selected_label(self) -> str:
        app = self.app
        try:
            _kind, obj, _meta = app._explorer_selection_object()
        except Exception:  # noqa: BLE001
            return "Project"
        return str(getattr(obj, "name", "Project")) if obj is not None else "Project"

    # -- analysis workspace -------------------------------------------------
    ANALYSIS_TOOL_GROUPS = (
        (
            "SUMMARISE",
            ("descriptive", "statistics", "batch_stats"),
        ),
        (
            "FIT & MODEL",
            ("regression", "fit", "slope"),
        ),
        (
            "PEAKS & SIGNALS",
            ("peaks", "deconvolution", "signal"),
        ),
    )

    def analysis_tools_card(self, active_tool: str) -> Any:
        children: list[Any] = []
        for group, tool_ids in self.ANALYSIS_TOOL_GROUPS:
            children.append(ui.text(group, tone="secondary"))
            for tool_id in tool_ids:
                spec = ANALYSIS_TOOLS.get(tool_id)
                if spec is None:
                    continue
                children.append(
                    ui.button(
                        spec.label,
                        id=f"analysis-tool-{tool_id}",
                        action=f"ui.analysis_tool:{tool_id}",
                        selected=tool_id == active_tool,
                    )
                )
        children.append(ui.text("IMAGE", tone="secondary"))
        children.append(
            ui.button(
                "Digitize from image",
                id="analysis-tool-digitize",
                action="analyze.digitize",
            )
        )
        return ui.card(
            [
                ui.hstack(
                    [
                        ui.text("Analysis tools", tone="primary"),
                        ui.badge(str(len(ANALYSIS_TOOLS) + 1), tone="neutral"),
                    ],
                    gap=6.0,
                ),
                *children,
            ],
            width=210.0,
        )

    def analysis_form_card(self, spec: Any, tool: str) -> Any:
        app = self.app
        sheet_source = str(
            app._analysis_form_values.get(f"{tool}:sheet")
            or app.state.active_sheet
            or app._first_sheet_source()
        )
        if app.state.project.sheet(sheet_source) is None:
            sheet_source = app.state.active_sheet or app._first_sheet_source()
        columns = app._columns_for(sheet_source)
        options = app._sheet_options()
        values = app._analysis_values(tool, sheet_source, columns)
        column_options = {
            "x": [(name, name) for name in columns],
            "y": [(name, name) for name in columns],
            "yerr": [("", "(none)"), *[(name, name) for name in columns]],
            "a": [(name, name) for name in columns],
            "b": [("", "(none)"), *[(name, name) for name in columns]],
        }
        try:
            fields = spec.to_nodes(
                values=values,
                sheet_options=options,
                column_options=column_options,
            )
        except Exception as exc:  # noqa: BLE001
            fields = [ui.text(f"Could not build analysis form: {exc}")]
        children: list[Any] = [
            ui.hstack(
                [
                    ui.text(spec.label, tone="primary"),
                    ui.badge(tool.upper()[:12], tone="info"),
                ],
                gap=6.0,
            ),
            ui.text(spec.description, tone="secondary"),
            ui.divider(),
            ui.text("INPUT DATA & PARAMETERS", tone="secondary"),
            ui.vstack(fields, gap=8.0)
            if fields
            else ui.text("This tool needs no inputs.", tone="secondary"),
            ui.divider(),
            ui.hstack(
                [
                    ui.button(
                        spec.submit_label,
                        id=f"analysis-run-{tool}",
                        action=spec.run_action,
                        selected=True,
                    ),
                    ui.button(
                        "Reset",
                        id="analysis-reset",
                        action="ui.analysis_reset",
                    ),
                ],
                gap=6.0,
            ),
            ui.text("⌘↵ to run · results update in place", tone="secondary"),
        ]
        return ui.card(children, width=296.0)

    def _analysis_result_card(self, result: Any) -> Any:
        app = self.app
        title = "Results"
        if result is None:
            return ui.card(
                [
                    ui.text(
                        "No analysis result yet",
                        id="ana-title",
                        tone="primary",
                    ),
                    ui.empty_state(
                        "Choose a tool, set its inputs and run it.",
                        description=(
                            "Results appear here with summary metrics, a curve preview "
                            "and actions to add columns, plot or annotate the figure."
                        ),
                        id="ana-placeholder",
                    ),
                ],
                title=title,
            )
        summary = dict(getattr(result, "summary", {}) or {})
        tables = dict(getattr(result, "tables", {}) or {})
        parameters = list(getattr(result, "parameters", []) or [])
        curves = dict(getattr(result, "curves", {}) or {})
        kind = str(getattr(result, "kind", "analysis"))
        children: list[Any] = [
            ui.hstack(
                [
                    ui.text(
                        str(getattr(result, "title", "Analysis result")),
                        id="ana-title",
                        tone="primary",
                    ),
                    ui.badge(kind.replace("_", " ").upper(), tone="success"),
                ],
                gap=6.0,
            )
        ]
        metric_nodes = [
            ui.metric(str(key).upper(), str(value))
            for key, value in list(summary.items())[:6]
        ]
        if metric_nodes:
            children.append(ui.grid(metric_nodes, columns=4, gap=6.0))
        preview = None
        try:
            from .analysis_preview import build_analysis_preview

            preview = build_analysis_preview(result, width=520.0, height=200.0)
        except Exception:  # noqa: BLE001 - preview must never break the workspace
            preview = None
        if preview is not None:
            children.append(
                ui.Node(
                    "scene2d",
                    {
                        "id": preview.id,
                        "scene": preview.scene_spec(),
                        "width": 520.0,
                        "height": 200.0,
                    },
                )
            )
        if parameters:
            children.append(ui.text("PARAMETERS", tone="secondary"))
            children.append(
                ui.table(
                    headers=["Parameter", "Value"],
                    rows=[
                        [str(item[0]), str(item[1])]
                        for item in parameters
                        if isinstance(item, (tuple, list)) and len(item) >= 2
                    ],
                    id="ana-parameters-table",
                )
            )
        if tables:
            table_name = next(iter(tables))
            table_rows = tables.get(table_name) or []
            if table_rows:
                headers = [str(cell) for cell in table_rows[0]]
                rows = [
                    [str(cell) for cell in row]
                    for row in table_rows[1:13]
                    if isinstance(row, (tuple, list))
                ]
                children.append(
                    ui.hstack(
                        [
                            ui.text(
                                f"Detected results · {table_name}", tone="secondary"
                            ),
                            ui.button(
                                "Export table",
                                id="ana-export-table",
                                action="export.bundle",
                            ),
                        ],
                        gap=6.0,
                    )
                )
                children.append(
                    ui.table(
                        headers=headers,
                        rows=rows,
                        id="ana-result-table",
                    )
                )
        if curves:
            curve_options = [(name, name) for name in curves]
            current_curve = (
                app._analysis_curve
                if app._analysis_curve in curves
                else curve_options[0][0]
            )
            sheet_options = app._sheet_options() or [("", "No sheet")]
            current_sheet = (
                app._analysis_sheet
                if app.state.project.sheet(str(app._analysis_sheet or "")) is not None
                else (app.state.active_sheet or sheet_options[0][0])
            )
            children.append(
                ui.hstack(
                    [
                        _sel(
                            "ana-result-curve",
                            "Curve",
                            current_curve,
                            curve_options,
                            "ui.analysis_result_curve",
                        ),
                        _sel(
                            "ana-result-sheet",
                            "Sheet",
                            current_sheet,
                            sheet_options,
                            "ui.analysis_result_sheet",
                        ),
                    ],
                    gap=6.0,
                )
            )
            children.append(
                ui.wrap(
                    [
                        ui.button(
                            "Add as columns",
                            id="ana-add-columns",
                            action="ui.analysis_add_columns",
                        ),
                        ui.button(
                            "Plot on active graph",
                            id="ana-plot-curve",
                            action="ui.analysis_plot_curve",
                            selected=True,
                        ),
                        ui.button(
                            "Annotate on graph",
                            id="ana-annotate",
                            action="ui.analysis_annotate",
                        ),
                    ],
                    gap=6.0,
                )
            )
        elif summary:
            children.append(
                ui.button(
                    "Annotate on graph",
                    id="ana-annotate",
                    action="ui.analysis_annotate",
                )
            )
        children.append(
            ui.text(
                "Provenance log updated · results return to the figure as columns, plots or annotations.",
                tone="secondary",
            )
        )
        return ui.card(children, title=title)

    def analysis_root(self) -> Any:
        app = self.app
        spec = ANALYSIS_TOOLS.get(app.analysis_tool) or next(
            iter(ANALYSIS_TOOLS.values())
        )
        tool = spec.id
        result_count = 1 if app.analysis_result is not None else 0
        heading = ui.section_header(
            "Analysis",
            "Run a method, inspect results, then add curves or annotations to the figure.",
        )
        badges = ui.wrap(
            [
                ui.badge(f"{result_count} results in session", tone="neutral"),
                ui.badge(
                    "Unsaved recipe" if app.state.dirty else "Recipe ready",
                    tone="warning" if app.state.dirty else "success",
                ),
            ],
            gap=6.0,
        )
        return ui.vstack(
            [
                self.menubar("analysis"),
                self.active_menu_panel("analysis"),
                self.toolbar("analysis"),
                self.palette_container("analysis"),
                self.dialog_slot("analysis"),
                heading,
                badges,
                ui.hstack(
                    [
                        self.analysis_tools_card(tool),
                        self.analysis_form_card(spec, tool),
                        self._analysis_result_card(app.analysis_result),
                    ],
                    id="analysis-workspace",
                    gap=8.0,
                ),
                self.status_bar("analysis"),
            ],
            gap=8.0,
            id=SECTION_ROOT_ID["analysis"],
        )

    # -- console workspace --------------------------------------------------
    def _console_scripts_panel(self, runtime: Any) -> Any:
        app = self.app
        script_path = str(app.dialog_data.get("console_script_path", "") or "")
        children: list[Any] = [
            ui.hstack(
                [
                    ui.text("Scripts & macros", tone="primary"),
                    ui.badge("LIVE", tone="success"),
                ],
                gap=6.0,
            ),
            ui.path_input(
                id="console-script-path",
                label="Script / macro file",
                value=script_path,
                mode="open_file",
                filters=[("Python", ["py"]), ("All files", ["*"])],
                recent_values=app.recent_projects(),
                action="ui.console_script_path",
                commit_action="ui.console_script_path",
                width=100.0,
            ),
            ui.wrap(
                [
                    ui.button(
                        "Run script…",
                        id="console-run-script",
                        action="tools.run_macro",
                    ),
                    ui.button(
                        "Save macro…",
                        id="console-save-macro",
                        action="tools.save_macro",
                    ),
                ],
                gap=4.0,
            ),
            ui.divider(),
            ui.text("MACROS", tone="secondary"),
        ]
        if app.recorder is not None and app.recorder.count > 0:
            children.append(
                ui.hstack(
                    [
                        ui.badge(
                            f"recorded · {app.recorder.count} commands", tone="info"
                        ),
                        ui.button(
                            "Record macro",
                            id="console-record-macro",
                            action="tools.record",
                            selected=bool(app.recorder.active),
                        ),
                    ],
                    gap=6.0,
                )
            )
        else:
            children.append(
                ui.button(
                    "Record macro",
                    id="console-record-macro",
                    action="tools.record",
                    selected=bool(app.recorder and app.recorder.active),
                )
            )
        children.append(ui.divider())
        children.append(ui.text("HISTORY", tone="secondary"))
        history = list(runtime.history[-8:]) if runtime is not None else []
        if history:
            for index, entry in enumerate(history):
                absolute = (
                    len(runtime.history) - len(history) + index
                    if runtime is not None
                    else index
                )
                short = entry.strip().splitlines()[0][:36]
                children.append(
                    ui.button(
                        short or "(empty)",
                        id=f"con-history-{absolute}",
                        action=f"ui.set_console_run:{absolute}",
                    )
                )
        else:
            children.append(ui.text("No commands yet.", tone="secondary"))
        children.append(ui.divider())
        children.append(ui.text("SCRIPT FOLDER", tone="secondary"))
        children.append(
            ui.text(
                "Choose a Python file above to run or save a recorded macro.",
                tone="secondary",
            )
        )
        return ui.card(children, title="Scripts & macros", width=230.0)

    def _console_main_panel(self, runtime: Any) -> Any:
        app = self.app
        transcript = runtime.transcript if runtime is not None else ""
        python_version = (
            runtime.python_version
            if runtime is not None and hasattr(runtime, "python_version")
            else "Python 3"
        )
        header = ui.hstack(
            [
                ui.text("Console · live project", tone="primary"),
                ui.badge(python_version, tone="neutral"),
                ui.badge("GraphMatrixAPI", tone="success"),
                ui.badge(
                    str(len(runtime.history)) + " history" if runtime else "0 history",
                    tone="neutral",
                ),
            ],
            gap=6.0,
        )
        suggestions: list[Any] = []
        if (
            runtime is not None
            and app.console_input.strip()
            and hasattr(runtime, "suggestions")
        ):
            entries = runtime.suggestions(app.console_input, limit=5)
            if entries:
                suggestions = [
                    ui.text(
                        "SUGGESTIONS · TAB TO ACCEPT · ESC DISMISS", tone="secondary"
                    )
                ]
                for entry in entries:
                    label = str(entry.get("label", ""))
                    kind = str(entry.get("kind", ""))
                    suggestions.append(
                        ui.button(
                            f"{label}    {kind}",
                            id="con-suggestion-"
                            + label.replace(".", "-").replace("(", ""),
                            action=f"ui.set_console_input:{label}",
                        )
                    )
        input_row = ui.wrap(
            [
                ui.badge(">>>", tone="success"),
                ui.text_input(
                    id="console-input",
                    label=None,
                    value=app.console_input,
                    placeholder="Type a Python expression or statement…",
                    action="ui.console_input",
                    commit_action="ui.console_run",
                    help="Enter runs the current line; api and project are in scope.",
                    width=300.0,
                ),
                ui.button(
                    "Run", id="console-run", action="ui.console_run", selected=True
                ),
                ui.button(
                    "↑ history",
                    id="console-history-prev",
                    action="ui.set_console_prev",
                ),
                ui.button(
                    "↓ next",
                    id="console-history-next",
                    action="ui.set_console_next",
                ),
                ui.button("Clear", id="console-clear", action="ui.console_clear"),
            ],
            gap=4.0,
        )
        return ui.vstack(
            [
                ui.card(
                    [
                        header,
                        ui.code(
                            transcript
                            or '>>> Console ready. Try: api.analyze("peaks")',
                            id="console-output",
                        ),
                        *suggestions,
                    ],
                    title=None,
                ),
                ui.card(
                    [
                        input_row,
                        ui.text(
                            "Shift+Enter newline · ↑↓ history · Tab complete · Ctrl+L clear",
                            tone="secondary",
                        ),
                    ],
                    title="Interactive Shell",
                ),
            ],
            id="console-main",
            gap=8.0,
            width=590.0,
        )

    def _console_session_panel(self, runtime: Any) -> Any:
        app = self.app
        if runtime is not None and hasattr(runtime, "last_run_ms"):
            last_run = f"{runtime.last_run_ms:g} ms"
            commands = str(runtime.last_run_commands)
            run_count = str(runtime.run_count)
            variables = runtime.variables_summary(limit=10)
        else:
            last_run = "—"
            commands = "0"
            run_count = "0"
            variables = []
        try:
            undo_step = f"{app.state.commands.current_id} of {len(app.state.commands.timeline) - 1}"
        except Exception:  # noqa: BLE001
            undo_step = "—"
        runtime_entries = [
            {
                "label": "Interpreter",
                "value": runtime.python_version if runtime is not None else "Python",
            },
            {"label": "Namespace", "value": "api, project"},
            {"label": "Project", "value": app.state.project.name},
            {"label": "Undo step", "value": undo_step},
            {"label": "Last run", "value": last_run},
        ]
        runtime_card = ui.card(
            [ui.metadata_list(entries=runtime_entries, id="con-runtime")],
            title="Runtime",
        )
        variable_entries = [
            {"label": str(item.get("name", "")), "value": str(item.get("detail", ""))}
            for item in variables
        ]
        variable_card = ui.card(
            [
                ui.metadata_list(entries=variable_entries, id="con-variables")
                if variable_entries
                else ui.text(
                    "No variables yet. Run a command to populate the namespace.",
                    tone="secondary",
                )
            ],
            title=f"Variables · {len(variable_entries)}",
        )
        recorder_active = bool(app.recorder and app.recorder.active)
        recorder_card = ui.card(
            [
                ui.hstack(
                    [
                        ui.text("Macro recorder", tone="primary"),
                        ui.badge(
                            "RECORDING" if recorder_active else "IDLE",
                            tone="warning" if recorder_active else "neutral",
                        ),
                    ],
                    gap=6.0,
                ),
                _toggle(
                    "con-record-toggle",
                    "Record commands as Python",
                    recorder_active,
                    "tools.record",
                ),
                ui.text(
                    "Every pushed command is captured with its arguments, then saved as a runnable script.",
                    tone="secondary",
                ),
                ui.wrap(
                    [
                        ui.button(
                            "Record",
                            id="con-record-button",
                            action="tools.record",
                            selected=recorder_active,
                        ),
                        ui.button(
                            "Run script…",
                            id="con-run-button",
                            action="tools.run_macro",
                        ),
                    ],
                    gap=4.0,
                ),
            ],
            title="Macro recorder",
        )
        last_run_card = ui.card(
            [
                ui.grid(
                    [
                        ui.metric("DURATION", last_run),
                        ui.metric("COMMANDS", commands),
                        ui.metric("RUNS", run_count),
                    ],
                    columns=3,
                    gap=6.0,
                )
            ],
            title="Last run",
        )
        quick = [
            ("api.analyze()", "Run analysis", 'api.analyze("peaks")'),
            ("api.add_columns()", "Add curve column", "api.add_columns("),
            ("api.plot()", "Plot on figure", "api.plot("),
            ("api.export()", "Export figure", "api.export("),
        ]
        quick_card = ui.card(
            [
                ui.button(
                    f"{label} — {desc}",
                    id=f"con-quick-{label.split('(')[0].replace('.', '-')}",
                    action=f"ui.set_console_input:{snippet}",
                )
                for label, desc, snippet in quick
            ],
            title="API quick reference",
        )
        return ui.vstack(
            [
                ui.hstack(
                    [
                        ui.text("Session", tone="primary"),
                        ui.badge("CONNECTED", tone="success"),
                    ],
                    gap=6.0,
                ),
                runtime_card,
                variable_card,
                recorder_card,
                last_run_card,
                quick_card,
            ],
            id="console-session",
            gap=8.0,
            width=270.0,
        )

    def console_root(self) -> Any:
        app = self.app
        runtime = app.console_runtime
        return ui.vstack(
            [
                self.menubar("console"),
                self.active_menu_panel("console"),
                self.toolbar("console"),
                self.palette_container("console"),
                self.dialog_slot("console"),
                ui.hstack(
                    [
                        self._console_scripts_panel(runtime),
                        self._console_main_panel(runtime),
                        self._console_session_panel(runtime),
                    ],
                    id="console-workspace",
                    gap=8.0,
                ),
                self.status_bar("console"),
            ],
            gap=8.0,
            id=SECTION_ROOT_ID["console"],
        )

    # -- timeline workspace -------------------------------------------------
    def timeline_items(self) -> tuple[list[dict[str, Any]], Any, set[int]]:
        commands = self.app.state.commands
        nodes = commands.timeline
        active_path = commands.active_path()
        active_ids = {node.id for node in active_path}
        items: list[dict[str, Any]] = []
        current = commands.current
        for node in reversed(nodes[-200:]):
            if node is current:
                marker = "●"
                state = "current"
            elif node.id in active_ids:
                marker = "○"
                state = "on active path"
            else:
                marker = "◇"
                state = "branch"
            depth = max(0, int(node.depth) - 1)
            indent = "  " * min(depth, 6) + (
                "↳ " if node.id not in active_ids and depth else ""
            )
            label = f"{marker} {indent}#{node.id}  {node.label}"
            items.append(
                {
                    "id": str(node.id),
                    "label": label,
                    "description": f"step {node.id} · {state} · depth {node.depth}"
                    + (" · redone" if node.id not in active_ids else ""),
                    "disabled": False,
                }
            )
        return items, current, active_ids

    def _timeline_selected_node(self) -> Any:
        app = self.app
        commands = app.state.commands
        target = app.timeline_selected_id
        if target is not None:
            try:
                return commands.node(target)
            except Exception:  # noqa: BLE001
                app.timeline_selected_id = None
        return commands.current

    def _timeline_history_card(
        self, commands: Any, items: list[Any], active_ids: set[int]
    ) -> Any:
        app = self.app
        current = commands.current
        if items:
            history: Any = ui.list_view(
                items,
                id="timeline-list",
                selected=str(
                    app.timeline_selected_id
                    if app.timeline_selected_id is not None
                    else current.id
                ),
                select_action="ui.timeline_goto",
            )
        else:
            history = ui.empty_state(
                "No history yet",
                description="Make an edit on the figure or worksheet to start the undo timeline.",
            )
        side_nodes = [
            node
            for node in commands.timeline
            if node.id not in active_ids and node.id != 0
        ]
        header = ui.hstack(
            [
                ui.text("History", tone="primary"),
                ui.badge("● Current", tone="success"),
                ui.badge("○ Command", tone="neutral"),
                ui.badge("◇ Branch", tone="info"),
                ui.text(
                    f"MAIN BRANCH · STEPS {commands.current_id}",
                    tone="secondary",
                ),
                ui.badge(f"{len(items)} shown", tone="neutral"),
                ui.button(
                    "Undo",
                    id="timeline-undo",
                    action="ui.undo",
                    disabled=not commands.can_undo,
                ),
                ui.button(
                    "Redo",
                    id="timeline-redo",
                    action="ui.redo",
                    disabled=not commands.can_redo,
                ),
            ],
            gap=6.0,
        )
        summary_bits = [
            ui.text(
                f"Current step {commands.current_id} of {len(commands.timeline) - 1} · "
                f"last action: {commands.last_change}",
                id="timeline-summary",
                tone="secondary",
            )
        ]
        if side_nodes:
            summary_bits.append(
                ui.badge(
                    f"SIDE BRANCH · {len(side_nodes)} step(s)",
                    tone="info",
                )
            )
        if app.timeline_compare_id is not None:
            summary_bits.append(
                ui.badge(
                    f"Comparing step {app.timeline_compare_id} with {commands.current_id}",
                    tone="warning",
                )
            )
        return ui.card(
            [
                header,
                *summary_bits,
                ui.text(
                    "Click any step to jump — future steps stay on their branch and can be redone.",
                    tone="secondary",
                ),
                ui.divider(),
                history,
                ui.text(
                    "Restoring rewinds the project; future steps remain on their branch.",
                    tone="secondary",
                ),
            ],
            title="Undo Timeline",
        )

    def _timeline_details_sidebar(self) -> Any:
        app = self.app
        commands = app.state.commands
        node = self._timeline_selected_node()
        command = getattr(node, "command", None)
        current = commands.current
        if node is current:
            state_badge = "CURRENT"
            state_tone = "success"
            state_text = "Current state"
        elif commands.is_active(node.id):
            state_badge = "PAST"
            state_tone = "neutral"
            state_text = "Past step · restore to rewind"
        else:
            state_badge = "BRANCH"
            state_tone = "info"
            state_text = "Future step · stays on its branch"
        entries = [
            {"label": "Step", "value": f"{node.id} of {len(commands.timeline) - 1}"},
            {
                "label": "Command",
                "value": type(command).__name__ if command is not None else "Start",
            },
            {"label": "Label", "value": str(node.label or "Start")},
            {
                "label": "Parent",
                "value": str(node.parent.id) if node.parent is not None else "—",
            },
            {"label": "Depth", "value": str(node.depth)},
            {
                "label": "Queue",
                "value": f"Step {node.id} of {len(commands.timeline) - 1} · redo {max(0, len(commands.timeline) - 1 - node.id)}",
            },
        ]
        try:
            created = time.strftime("%H:%M:%S", time.localtime(node.created_at))
        except Exception:  # noqa: BLE001
            created = "—"
        if command is not None:
            fields = []
            for name in (
                "target",
                "sheet",
                "graph",
                "column",
                "layer",
                "plot",
                "label",
            ):
                if hasattr(command, name):
                    value = getattr(command, name)
                    text = getattr(value, "name", None) or str(value)
                    if text:
                        fields.append({"label": name.title(), "value": text[:80]})
            entries.extend(fields[:4])
        detail_children: list[Any] = [
            ui.hstack(
                [
                    ui.text("Step details", tone="primary"),
                    ui.badge(f"STEP {node.id}", tone="success"),
                ],
                gap=6.0,
            ),
            ui.hstack(
                [
                    ui.text(str(node.label or "Start"), tone="primary"),
                    ui.badge(state_badge, tone=state_tone),
                ],
                gap=6.0,
            ),
            ui.text(f"{state_text} · {created}", tone="secondary"),
            ui.metadata_list(entries=entries, id="timeline-step-metadata"),
            ui.text("AFFECTS", tone="secondary"),
            ui.wrap(
                [
                    ui.badge(app.state.project.name, tone="info"),
                    ui.badge(
                        f"Step {node.id} · {len(node.children)} branch(es)",
                        tone="neutral",
                    ),
                    ui.badge("UNDOABLE", tone="success"),
                ],
                gap=4.0,
            ),
            ui.divider(),
            ui.text("NAMED VERSIONS", tone="secondary"),
        ]
        versions = app.state.project.versions
        if versions:
            for version in versions[-5:]:
                name = str(version.get("name", ""))
                created_text = str(version.get("created", ""))
                note = str(version.get("note", ""))
                detail_children.append(
                    ui.hstack(
                        [
                            ui.text(
                                f"{name}"
                                + (f" · {note}" if note else "")
                                + f" ({created_text})",
                                tone="secondary",
                            ),
                            ui.button(
                                "Restore",
                                id=f"timeline-restore-{name}",
                                action=f"ui.version_restore:{name}",
                            ),
                        ],
                        gap=4.0,
                    )
                )
        else:
            detail_children.append(ui.text("No named versions yet.", tone="secondary"))
        detail_children.extend(
            [
                ui.button(
                    "Create version from here",
                    id="timeline-create-version",
                    action="ui.timeline_create_version",
                    selected=True,
                ),
                ui.button(
                    "Copy undo snippet",
                    id="timeline-copy-snippet",
                    action="ui.timeline_copy",
                ),
                ui.text(
                    "Restoring rewinds the project; future steps remain on their branch.",
                    tone="secondary",
                ),
            ]
        )
        if app.copied_snippet:
            detail_children.append(ui.code(app.copied_snippet, id="timeline-snippet"))
        return ui.vstack(
            [ui.card(detail_children, title="Step details")],
            id="timeline-side",
            gap=8.0,
            width=INSPECTOR_WIDTH,
        )

    def timeline_root(self) -> Any:
        app = self.app
        commands = app.state.commands
        items, _current, active_ids = self.timeline_items()
        branches = 0
        try:
            root_children = len(commands.root.children)
            branches = max(0, root_children - 1)
            branches += sum(1 for node in commands.timeline if len(node.children) > 1)
        except Exception:  # noqa: BLE001
            branches = 0
        versions = len(app.state.project.versions)
        heading = ui.section_header(
            "Timeline",
            "Branching undo history — click any step to jump; future steps stay on their branch.",
        )
        badges = ui.wrap(
            [
                ui.badge(
                    f"{max(0, len(commands.timeline) - 1)} steps · {max(1, len(active_ids))} branches",
                    tone="neutral",
                ),
                ui.badge(f"{versions} named versions", tone="info"),
            ],
            gap=6.0,
        )
        return ui.vstack(
            [
                self.menubar("timeline"),
                self.active_menu_panel("timeline"),
                self.toolbar("timeline"),
                self.palette_container("timeline"),
                self.dialog_slot("timeline"),
                heading,
                badges,
                ui.hstack(
                    [
                        self._timeline_history_card(commands, items, active_ids),
                        self._timeline_details_sidebar(),
                    ],
                    id="timeline-workspace",
                    gap=10.0,
                ),
                self.status_bar("timeline"),
            ],
            gap=8.0,
            id=SECTION_ROOT_ID["timeline"],
        )

    # -- dialogs ------------------------------------------------------------
    def _dfield(
        self,
        name: str,
        field: str,
        label: str,
        value: Any,
        *,
        placeholder: str | None = None,
        help: str | None = None,
    ) -> Any:
        return _ti(
            f"dlg-{name}-{field}",
            label,
            value,
            f"ui.dialog_field:{field}",
            placeholder=placeholder,
            help=help,
        )

    def _dnum(
        self,
        name: str,
        field: str,
        label: str,
        value: Any,
        *,
        minimum: float | None = None,
        maximum: float | None = None,
        step: float | None = 1.0,
        precision: int | None = None,
        unit: str | None = None,
        allow_blank: bool = False,
        placeholder: str | None = None,
        help: str | None = None,
    ) -> Any:
        field_action = f"ui.dialog_field:{field}"
        return _num(
            f"dlg-{name}-{field}",
            label,
            value,
            field_action,
            minimum=minimum,
            maximum=maximum,
            step=step,
            precision=precision,
            unit=unit,
            help=help,
            placeholder=placeholder,
            allow_blank=allow_blank,
            action=None if allow_blank else field_action,
        )

    def _dsel(
        self,
        name: str,
        field: str,
        label: str,
        value: Any,
        options: Any,
        *,
        action: str | None = None,
        help: str | None = None,
    ) -> Any:
        return _sel(
            f"dlg-{name}-{field}",
            label,
            value,
            options,
            action or f"ui.dialog_select:{field}",
            help=help,
        )

    def _dcheck(
        self,
        name: str,
        field: str,
        label: str,
        value: bool,
        *,
        action: str | None = None,
    ) -> Any:
        return _chk(
            f"dlg-{name}-{field}",
            label,
            value,
            action or f"ui.dialog_toggle:{field}",
        )

    def _dtoggle(
        self,
        name: str,
        field: str,
        label: str,
        value: bool,
        *,
        help: str | None = None,
    ) -> Any:
        return _toggle(
            f"dlg-{name}-{field}",
            label,
            value,
            f"ui.dialog_toggle:{field}",
            help=help,
        )

    def _dpath(
        self,
        name: str,
        field: str,
        label: str,
        value: str,
        *,
        mode: str = "open_file",
        filters: Any = (),
        recent: Any = (),
        help: str | None = None,
    ) -> Any:
        return ui.path_input(
            id=f"dlg-{name}-{field}",
            label=label,
            value=value or "",
            mode=mode,
            filters=list(filters),
            recent_values=list(recent),
            action=f"ui.dialog_path:{field}",
            commit_action=f"ui.dialog_path:{field}",
            help=help,
            width=560.0,
        )

    def _prefix_node(self, node: Any, prefix: str) -> Any:
        from gpui_toolkit.ui import Node

        if not isinstance(node, Node):
            return node
        props = dict(node.props)
        if isinstance(props.get("id"), str):
            props["id"] = prefix + props["id"]
        children = tuple(
            self._prefix_node(child, prefix) for child in (node.children or ())
        )
        return Node(node.kind, props, children)

    def _dialog_button(
        self,
        name: str,
        label: str,
        action: str,
        *,
        selected: bool = False,
        disabled: bool = False,
    ) -> Any:
        return ui.button(
            label,
            id=f"dlg-{name}-{action.replace('.', '-').replace(':', '-')}-{label.lower().replace(' ', '-')}",
            action=action,
            selected=selected,
            disabled=disabled,
        )

    def dialog_node(self, sec: str = "figure") -> Any:
        app = self.app
        name = app.open_dialog or ""
        data = app.dialog_data
        handlers = {
            "open_project": self._dlg_open_project,
            "save_as": self._dlg_save_as,
            "import": self._dlg_import,
            "export_graph": self._dlg_export_graph,
            "export_all": self._dlg_export_all,
            "export_sheet": self._dlg_export_sheet,
            "export_script": self._dlg_export_script,
            "export_bundle": self._dlg_export_bundle,
            "save_template": self._dlg_save_template,
            "apply_template": self._dlg_apply_template,
            "preferences": self._dlg_preferences,
            "shortcuts": self._dlg_shortcuts,
            "about": self._dlg_about,
            "guide": self._dlg_guide,
            "methods": self._dlg_methods,
            "log": self._dlg_log,
            "live": self._dlg_live,
            "batch_import": self._dlg_batch_import,
            "batch_analysis": self._dlg_batch_analysis,
            "digitize": self._dlg_digitize,
            "add_plot": self._dlg_add_plot,
            "analysis": self._dlg_analysis,
            "rename": self._dlg_rename,
            "confirm_delete_data": self._dlg_confirm_delete_data,
            "confirm_discard": self._dlg_confirm_discard,
            "versions": self._dlg_versions,
            "theme": self._dlg_theme,
            "graph_type": self._dlg_graph_type,
            "journal": self._dlg_journal,
            "palette_info": self._dlg_palette_info,
            "console": self._dlg_console,
            "save_macro": self._dlg_save_macro,
            "run_script": self._dlg_run_script,
            "formula": self._dlg_formula,
            "fill_column": self._dlg_fill_column,
            "timeline": self._dlg_timeline,
            "error": self._dlg_error,
            "color": self._dlg_color,
        }
        builder = handlers.get(name)
        if builder is None:
            return ui.dialog(
                id=f"dlg-{name or 'none'}",
                title="Dialog",
                content=[ui.text(f"Unknown dialog {name!r}.", tone="secondary")],
                footer=[self._dialog_button(name, "Close", "dialog.cancel")],
                close_action="dialog.cancel",
            )
        return builder(name, data)

    def _dialog_shell(
        self,
        name: str,
        title: str,
        content: list[Any],
        footer: list[Any],
        *,
        size: str = "lg",
    ) -> Any:
        app = self.app
        body = list(content)
        if app.dialog_error:
            body.insert(
                0,
                ui.alert(app.dialog_error, id=f"dlg-{name}-error", variant="error"),
            )
        if app.dialog_message:
            body.append(
                ui.alert(
                    app.dialog_message,
                    id=f"dlg-{name}-message",
                    variant="success",
                )
            )
        if not footer:
            footer = [self._dialog_button(name, "Close", "dialog.cancel")]
        return ui.dialog(
            id=f"dlg-{name}",
            title=title,
            content=body,
            footer=footer,
            size=size,
            close_action="dialog.cancel",
        )

    def _dlg_open_project(self, name: str, data: dict[str, Any]) -> Any:
        return self._dialog_shell(
            name,
            "Open Project",
            [
                self._dpath(
                    name,
                    "path",
                    "Project file (.rsproj)",
                    str(data.get("path", "")),
                    mode="open_file",
                    filters=[("GraphMatrix project", ["rsproj"]), ("All files", ["*"])],
                    recent=self.app.recent_projects(),
                    help="Type a path or browse for a saved .rsproj project.",
                )
            ],
            [
                self._dialog_button(name, "Cancel", "dialog.cancel"),
                self._dialog_button(name, "Open", "dialog.confirm"),
            ],
            size="md",
        )

    def _dlg_save_as(self, name: str, data: dict[str, Any]) -> Any:
        default = str(
            data.get("path")
            or self.app.state.project_path
            or f"{self.app.state.project.name}.rsproj"
        )
        return self._dialog_shell(
            name,
            "Save Project As",
            [
                self._dpath(
                    name,
                    "path",
                    "Project file (.rsproj)",
                    default,
                    mode="save_file",
                    filters=[("GraphMatrix project", ["rsproj"])],
                    recent=self.app.recent_projects(),
                )
            ],
            [
                self._dialog_button(name, "Cancel", "dialog.cancel"),
                self._dialog_button(name, "Save", "dialog.confirm"),
            ],
            size="md",
        )

    def _dlg_import(self, name: str, data: dict[str, Any]) -> Any:
        preview = data.get("_preview")
        content: list[Any] = [
            self._dpath(
                name,
                "path",
                "Data file",
                str(data.get("path", "")),
                mode="open_file",
                filters=[
                    (
                        "Data files",
                        [
                            "csv",
                            "tsv",
                            "txt",
                            "dat",
                            "xlsx",
                            "xlsm",
                            "parquet",
                            "h5",
                            "hdf5",
                            "nc",
                        ],
                    ),
                    ("All files", ["*"]),
                ],
                recent=self.app.recent_paths(),
                help="CSV/TSV/TXT/DAT, Excel, Parquet or HDF5/NetCDF.",
            ),
            ui.grid(
                [
                    self._dsel(
                        name,
                        "encoding",
                        "Encoding",
                        str(data.get("encoding", "Auto-detect")),
                        [
                            ("Auto-detect", "Auto-detect"),
                            ("utf-8", "UTF-8"),
                            ("cp1252", "Windows-1252 / Latin-1"),
                            ("utf-16", "UTF-16"),
                        ],
                    ),
                    self._dsel(
                        name,
                        "delimiter",
                        "Delimiter",
                        str(data.get("delimiter", "Auto-detect")),
                        [
                            ("Auto-detect", "Auto-detect"),
                            (",", "Comma"),
                            ("\\t", "Tab"),
                            (";", "Semicolon"),
                            ("|", "Pipe"),
                        ],
                    ),
                    self._dsel(
                        name,
                        "header",
                        "Header row",
                        str(data.get("header", "Auto-detect")),
                        [
                            ("Auto-detect", "Auto-detect"),
                            ("true", "First row is a header"),
                            ("false", "No header row"),
                        ],
                    ),
                    self._dnum(
                        name,
                        "skip_rows",
                        "Skip rows",
                        data.get("skip_rows", 0),
                        minimum=0,
                        maximum=1_000_000,
                        step=1,
                        precision=0,
                    ),
                ],
                columns=2,
                gap=8.0,
            ),
        ]
        if preview:
            content.append(ui.heading("Preview (first 15 rows)", level=3))
            content.append(
                ui.table(
                    headers=list(preview.get("headers", [])),
                    rows=list(preview.get("rows", [])),
                    id=f"dlg-{name}-preview",
                )
            )
        footer = [
            self._dialog_button(name, "Cancel", "dialog.cancel"),
            self._dialog_button(name, "Preview", "dialog.secondary"),
            self._dialog_button(name, "Import", "dialog.confirm"),
        ]
        return self._dialog_shell(name, "Import Data", content, footer, size="lg")

    def _export_common_fields(self, name: str, data: dict[str, Any]) -> list[Any]:
        fmt = str(data.get("format", "pdf"))
        return [
            self._dsel(
                name,
                "format",
                "Format",
                fmt,
                [(ext, ext.upper()) for ext in SUPPORTED_FORMATS],
            ),
            ui.grid(
                [
                    self._dnum(
                        name,
                        "width_mm",
                        "Width",
                        data.get("width_mm", 180.0),
                        minimum=1.0,
                        maximum=5000.0,
                        step=1.0,
                        precision=1,
                        unit="mm",
                    ),
                    self._dnum(
                        name,
                        "height_mm",
                        "Height",
                        data.get("height_mm", 120.0),
                        minimum=1.0,
                        maximum=5000.0,
                        step=1.0,
                        precision=1,
                        unit="mm",
                    ),
                    self._dnum(
                        name,
                        "dpi",
                        "Resolution",
                        data.get("dpi", 300),
                        minimum=36,
                        maximum=2400,
                        step=1,
                        precision=0,
                        unit="DPI",
                    ),
                    self._dcheck(
                        name,
                        "transparent",
                        "Transparent background",
                        bool(data.get("transparent", False)),
                    ),
                    self._dcheck(
                        name,
                        "white_background",
                        "White print background",
                        bool(data.get("white_background", False)),
                    ),
                    self._dcheck(
                        name,
                        "show_grid",
                        "Grid lines",
                        bool(data.get("show_grid", False)),
                    ),
                    self._dcheck(
                        name,
                        "match_aspect",
                        "Match on-screen proportions",
                        bool(data.get("match_aspect", True)),
                    ),
                ],
                columns=2,
                gap=8.0,
            ),
        ]

    def _dlg_export_graph(self, name: str, data: dict[str, Any]) -> Any:
        app = self.app
        graph = app.state.active_graph
        fmt = str(data.get("format", "pdf")).lower()
        default = str(data.get("path") or f"{graph.name if graph else 'Graph'}.{fmt}")
        width_mm = data.get("width_mm", 180.0)
        height_mm = data.get("height_mm", 120.0)
        dpi = data.get("dpi", 300)
        try:
            px_w = round(float(width_mm) / 25.4 * float(dpi))
            px_h = round(float(height_mm) / 25.4 * float(dpi))
        except (TypeError, ValueError):
            px_w, px_h = 0, 0
        layer = app._selected_layer() or (
            graph.first_layer if graph is not None else None
        )
        layer_index = (
            graph.layers.index(layer) + 1
            if graph is not None and layer in graph.layers
            else 1
        )
        preview_card = ui.card(
            [
                ui.hstack(
                    [
                        ui.badge("PREVIEW", tone="success"),
                        ui.text(
                            "Publication-ready, WYSIWYG output",
                            tone="primary",
                        ),
                    ],
                    gap=6.0,
                ),
                ui.text(
                    str(
                        getattr(graph, "title", "")
                        or (graph.name if graph else "Figure")
                    ),
                    tone="primary",
                ),
                ui.text(
                    f"{width_mm} × {height_mm} mm at {dpi} DPI · {px_w} × {px_h} px",
                    tone="secondary",
                ),
                ui.wrap(
                    [
                        ui.badge("Layout overrides", tone="info"),
                        ui.badge("Annotations + drawings", tone="info"),
                        ui.badge(
                            (
                                graph_type_label(graph.graph_type)
                                if graph is not None
                                else "Single panel"
                            ),
                            tone="neutral",
                        ),
                    ],
                    gap=4.0,
                ),
                ui.text(
                    f"{(graph.name if graph is not None else 'Graph')} · Layer {layer_index} · Figure {max(1, app.state.active_graph_index + 1)}",
                    tone="secondary",
                ),
            ],
            title="Export preview",
            width=300.0,
        )
        format_meta = {
            "png": ("PNG", "Raster"),
            "pdf": ("PDF", "Vector"),
            "svg": ("SVG", "Vector"),
            "eps": ("EPS", "Vector"),
            "tif": ("TIFF", "Raster"),
            "jpg": ("JPEG", "Raster"),
        }
        format_cards: list[Any] = []
        for ext in SUPPORTED_FORMATS:
            label, kind = format_meta.get(ext, (ext.upper(), "File"))
            format_cards.append(
                ui.selectable_card(
                    label,
                    description=kind,
                    selected=ext == fmt,
                    id=f"dlg-export_graph-format-{ext}",
                    action=f"ui.dialog_format:{ext}",
                )
            )
        options_card = ui.card(
            [
                ui.grid(
                    [
                        self._dnum(
                            name,
                            "width_mm",
                            "Width",
                            width_mm,
                            minimum=1.0,
                            maximum=5000.0,
                            step=1.0,
                            precision=1,
                            unit="mm",
                        ),
                        self._dnum(
                            name,
                            "height_mm",
                            "Height",
                            height_mm,
                            minimum=1.0,
                            maximum=5000.0,
                            step=1.0,
                            precision=1,
                            unit="mm",
                        ),
                        self._dnum(
                            name,
                            "dpi",
                            "Resolution",
                            dpi,
                            minimum=36,
                            maximum=2400,
                            step=1,
                            precision=0,
                            unit="DPI",
                        ),
                    ],
                    columns=3,
                    gap=8.0,
                ),
                self._dtoggle(
                    name,
                    "preserve_view",
                    "Preserve zoom / pan",
                    bool(data.get("preserve_view", False)),
                    help="Keep the current canvas zoom and pan limits when exporting.",
                ),
                ui.text("OPTIONS", tone="secondary"),
                ui.grid(
                    [
                        self._dcheck(
                            name,
                            "transparent",
                            "Transparent background",
                            bool(data.get("transparent", False)),
                        ),
                        self._dcheck(
                            name,
                            "white_background",
                            "White print background",
                            bool(data.get("white_background", False)),
                        ),
                        self._dcheck(
                            name,
                            "show_grid",
                            "Include grid lines",
                            bool(data.get("show_grid", False)),
                        ),
                        self._dcheck(
                            name,
                            "match_aspect",
                            "Match on-screen proportions",
                            bool(data.get("match_aspect", True)),
                        ),
                    ],
                    columns=2,
                    gap=6.0,
                ),
            ],
            title="Format & options",
        )
        save_card = ui.card(
            [
                self._dpath(
                    name,
                    "path",
                    "Save to",
                    default,
                    mode="save_file",
                    filters=[(ext.upper(), [ext]) for ext in SUPPORTED_FORMATS],
                    recent=self.app.recent_projects(),
                ),
            ],
            title="Save destination",
        )
        footer_children = ui.hstack(
            [
                ui.text(
                    f"Honours export defaults & WYSIWYG overrides · {fmt.upper()}",
                    tone="secondary",
                ),
                ui.button(
                    "Export all graphs…",
                    id="dlg-export-all-graphs",
                    action="export.all_graphs",
                ),
            ],
            gap=8.0,
        )
        content = [
            ui.hstack(
                [preview_card, ui.vstack([options_card, save_card], gap=8.0)], gap=10.0
            ),
            format_cards,
            footer_children,
        ]
        title = "Export figure"
        return self._dialog_shell(
            name,
            title,
            content,
            [
                self._dialog_button(name, "Cancel", "dialog.cancel"),
                self._dialog_button(name, f"Export {fmt.upper()}", "dialog.confirm"),
            ],
            size="xl",
        )

    def _dlg_export_all(self, name: str, data: dict[str, Any]) -> Any:
        return self._dialog_shell(
            name,
            "Export All Graphs",
            [
                self._dpath(
                    name,
                    "directory",
                    "Output folder",
                    str(data.get("directory", "")),
                    mode="directory",
                    help="Every graph in the project is written to this folder.",
                ),
                *self._export_common_fields(name, data),
            ],
            [
                self._dialog_button(name, "Cancel", "dialog.cancel"),
                self._dialog_button(name, "Export All", "dialog.confirm"),
            ],
            size="lg",
        )

    def _dlg_export_sheet(self, name: str, data: dict[str, Any]) -> Any:
        sheet = self.app._current_sheet()
        default = str(data.get("path") or f"{sheet.name if sheet else 'Sheet1'}.csv")
        return self._dialog_shell(
            name,
            "Export Worksheet as CSV",
            [
                self._dpath(
                    name,
                    "path",
                    "CSV file",
                    default,
                    mode="save_file",
                    filters=[("CSV", ["csv"])],
                )
            ],
            [
                self._dialog_button(name, "Cancel", "dialog.cancel"),
                self._dialog_button(name, "Export", "dialog.confirm"),
            ],
            size="md",
        )

    def _dlg_export_script(self, name: str, data: dict[str, Any]) -> Any:
        default = str(data.get("path") or f"{self.app.state.project.name}.py")
        return self._dialog_shell(
            name,
            "Export Project as Python Script",
            [
                self._dpath(
                    name,
                    "path",
                    "Python file",
                    default,
                    mode="save_file",
                    filters=[("Python", ["py"])],
                )
            ],
            [
                self._dialog_button(name, "Cancel", "dialog.cancel"),
                self._dialog_button(name, "Export", "dialog.confirm"),
            ],
            size="md",
        )

    def _dlg_export_bundle(self, name: str, data: dict[str, Any]) -> Any:
        return self._dialog_shell(
            name,
            "Export Analysis Bundle",
            [
                self._dpath(
                    name,
                    "directory",
                    "Bundle folder",
                    str(data.get("directory", "")),
                    mode="directory",
                    help="Writes the project, CSV data, figures, reproduce.py, methods.md and provenance.json.",
                )
            ],
            [
                self._dialog_button(name, "Cancel", "dialog.cancel"),
                self._dialog_button(name, "Export Bundle", "dialog.confirm"),
            ],
            size="lg",
        )

    def _dlg_save_template(self, name: str, data: dict[str, Any]) -> Any:
        graph = self.app.state.active_graph
        default = str(data.get("path") or f"{graph.name if graph else 'Graph'}.rstpl")
        return self._dialog_shell(
            name,
            "Save Style Template",
            [
                self._dpath(
                    name,
                    "path",
                    "Template file",
                    default,
                    mode="save_file",
                    filters=[("GraphMatrix template", ["rstpl", "json"])],
                )
            ],
            [
                self._dialog_button(name, "Cancel", "dialog.cancel"),
                self._dialog_button(name, "Save", "dialog.confirm"),
            ],
            size="md",
        )

    def _dlg_apply_template(self, name: str, data: dict[str, Any]) -> Any:
        return self._dialog_shell(
            name,
            "Apply Style Template",
            [
                self._dpath(
                    name,
                    "path",
                    "Template file",
                    str(data.get("path", "")),
                    mode="open_file",
                    filters=[("GraphMatrix template", ["rstpl", "json"])],
                )
            ],
            [
                self._dialog_button(name, "Cancel", "dialog.cancel"),
                self._dialog_button(name, "Apply", "dialog.confirm"),
            ],
            size="md",
        )

    def _dlg_preferences(self, name: str, data: dict[str, Any]) -> Any:
        app = self.app
        prefs = app.prefs
        shell_theme = str(
            data.get(
                "shell_theme",
                prefs.get("shell_theme", "dark"),
            )
        )
        card = ui.card(
            [
                ui.grid(
                    [
                        self._dsel(
                            name,
                            "theme",
                            "Canvas / app theme",
                            str(data.get("theme", prefs.get("theme", app.app_theme))),
                            [
                                (tid, tid.replace("-", " ").title())
                                for tid in sorted(app._theme_ids())
                            ],
                        ),
                        self._dsel(
                            name,
                            "shell_theme",
                            "Window chrome",
                            shell_theme,
                            list(SHELL_THEMES),
                            action="theme:ui.shell_theme",
                        ),
                        self._dsel(
                            name,
                            "default_graph_type",
                            "Default graph type",
                            str(prefs.get("default_graph_type", "simple")),
                            [
                                (gtype.value, GRAPH_TYPE_LABELS[gtype.value])
                                for gtype in GRAPH_TYPES
                            ],
                        ),
                        self._dsel(
                            name,
                            "export_format",
                            "Default export format",
                            str(prefs.get("export_format", "pdf")),
                            [(ext, ext.upper()) for ext in SUPPORTED_FORMATS],
                        ),
                        self._dnum(
                            name,
                            "export_dpi",
                            "Default export DPI",
                            prefs.get("export_dpi", 300),
                            minimum=36,
                            maximum=2400,
                            step=1,
                            precision=0,
                            unit="DPI",
                        ),
                        self._dnum(
                            name,
                            "new_column_decimals",
                            "New column decimals (-1 = auto)",
                            prefs.get("new_column_decimals", -1),
                            minimum=-1,
                            maximum=12,
                            step=1,
                            precision=0,
                        ),
                        self._dnum(
                            name,
                            "export_width_mm",
                            "Default width",
                            prefs.get("export_width_mm", 100.0),
                            minimum=1.0,
                            maximum=5000.0,
                            step=1.0,
                            precision=1,
                            unit="mm",
                        ),
                        self._dnum(
                            name,
                            "export_height_mm",
                            "Default height",
                            prefs.get("export_height_mm", 75.0),
                            minimum=1.0,
                            maximum=5000.0,
                            step=1.0,
                            precision=1,
                            unit="mm",
                        ),
                        self._dnum(
                            name,
                            "autosave_minutes",
                            "Autosave interval (0 = off)",
                            prefs.get("autosave_minutes", 5),
                            minimum=0,
                            maximum=240,
                            step=1,
                            precision=0,
                            unit="min",
                        ),
                    ],
                    columns=2,
                    gap=8.0,
                ),
                ui.divider(),
                ui.grid(
                    [
                        self._dtoggle(
                            name,
                            "export_transparent",
                            "Transparent export background",
                            bool(prefs.get("export_transparent", False)),
                        ),
                        self._dtoggle(
                            name,
                            "export_white_background",
                            "White print background",
                            bool(prefs.get("export_white_background", False)),
                        ),
                        self._dtoggle(
                            name,
                            "export_match_aspect",
                            "Match on-screen proportions",
                            bool(prefs.get("export_match_aspect", True)),
                        ),
                        self._dtoggle(
                            name,
                            "wheel_zoom",
                            "Ctrl+wheel zoom on canvas",
                            bool(prefs.get("wheel_zoom", True)),
                        ),
                        self._dtoggle(
                            name,
                            "warn_on_discard",
                            "Warn before discarding unsaved changes",
                            bool(prefs.get("warn_on_discard", True)),
                        ),
                    ],
                    columns=2,
                    gap=6.0,
                ),
            ],
        )
        return self._dialog_shell(
            name,
            "Preferences",
            [card],
            [
                self._dialog_button(name, "Restore Defaults", "dialog.reset"),
                self._dialog_button(name, "Cancel", "dialog.cancel"),
                self._dialog_button(name, "Apply", "dialog.confirm"),
            ],
            size="lg",
        )

    def _dlg_shortcuts(self, name: str, data: dict[str, Any]) -> Any:
        app = self.app
        registry = app._actions
        if registry is None:
            return self._dialog_shell(name, "Keyboard Shortcuts", [], [])
        entries = [spec for spec in registry.specs() if spec.enabled]
        selected_id = str(data.get("action", "ui.save"))
        selected = registry.get(selected_id)
        items = []
        query = str(data.get("filter", "")).strip().casefold()
        for spec in entries:
            if (
                query
                and query not in spec.label.casefold()
                and query not in spec.id.casefold()
            ):
                continue
            shortcut = registry.shortcut_for(spec.id) or ""
            override = spec.id in registry.shortcut_overrides()
            description = f"{spec.category} · {shortcut or 'unbound'}"
            if override:
                description += " · custom"
            items.append(
                {
                    "id": spec.id,
                    "label": spec.label,
                    "description": description,
                    "disabled": False,
                }
            )
        if not items:
            items.append(
                {
                    "id": "__none__",
                    "label": "No matching actions",
                    "description": "Check your filter",
                    "disabled": True,
                }
            )
        content = [
            self._dfield(
                name,
                "filter",
                "Filter actions",
                data.get("filter", ""),
                placeholder="type to filter",
            ),
            ui.list_view(
                items,
                id=f"dlg-{name}-actions",
                selected=selected_id if selected is not None else None,
                select_action="ui.shortcuts_select",
            ),
        ]
        if selected is not None:
            content.extend(
                [
                    ui.text(
                        f"Editing: {selected.label} ({selected.id})",
                        id=f"dlg-{name}-selected",
                        tone="secondary",
                    ),
                    self._dfield(
                        name,
                        "shortcut",
                        "Shortcut (e.g. Ctrl+Alt+E)",
                        data.get("shortcut", registry.shortcut_for(selected.id) or ""),
                        placeholder="blank to unbind",
                    ),
                    ui.hstack(
                        [
                            self._dialog_button(
                                name, "Set Shortcut", "dialog.secondary"
                            ),
                            self._dialog_button(
                                name, "Restore This Default", "dialog.reset_one"
                            ),
                            self._dialog_button(
                                name, "Restore All Defaults", "dialog.reset"
                            ),
                        ],
                        gap=6.0,
                    ),
                ]
            )
        return self._dialog_shell(
            name,
            "Keyboard Shortcuts",
            content,
            [
                self._dialog_button(name, "Close", "dialog.cancel"),
            ],
            size="lg",
        )

    def _dlg_about(self, name: str, data: dict[str, Any]) -> Any:
        app = self.app
        try:
            from graphmatrix import __version__ as gm_version
        except Exception:  # noqa: BLE001
            gm_version = "unknown"
        try:
            import gpui_toolkit

            gpui_version = getattr(gpui_toolkit, "__version__", "unknown")
        except Exception:  # noqa: BLE001
            gpui_version = "not installed"
        content = [
            ui.heading("GraphMatrix", level=2),
            ui.text("Scientific data analysis and graphing - GPUI desktop frontend."),
            ui.hstack(
                [
                    ui.badge("GPUI desktop", tone="info"),
                    ui.badge("Experimental", tone="warning"),
                    ui.badge("MIT licensed", tone="neutral"),
                ],
                gap=6.0,
            ),
            ui.metadata_list(
                entries=[
                    {"label": "GraphMatrix version", "value": str(gm_version)},
                    {"label": "GPUI toolkit", "value": str(gpui_version)},
                    {"label": "Python", "value": __import__("sys").version.split()[0]},
                    {
                        "label": "Project",
                        "value": str(app.state.project_path or "(unsaved)"),
                    },
                    {"label": "License", "value": "MIT"},
                ],
                id=f"dlg-{name}-metadata",
            ),
            ui.text("https://github.com/hitaishi2222/GraphMatrix", tone="secondary"),
        ]
        return self._dialog_shell(
            name,
            "About GraphMatrix",
            content,
            [self._dialog_button(name, "Close", "dialog.cancel")],
            size="md",
        )

    def _dlg_guide(self, name: str, data: dict[str, Any]) -> Any:
        from pathlib import Path

        guide = Path(__file__).resolve().parents[3] / "docs" / "USAGE.md"
        try:
            text = guide.read_text(encoding="utf-8")
        except OSError:
            text = (
                "# GraphMatrix\n\nUse File > Import Data to load data, Data > Add Graph "
                "to create a figure, and Analyze > ... to run analysis."
            )
        return self._dialog_shell(
            name,
            "User Guide",
            [ui.markdown(text, id=f"dlg-{name}-markdown")],
            [self._dialog_button(name, "Close", "dialog.cancel")],
            size="lg",
        )

    def _dlg_methods(self, name: str, data: dict[str, Any]) -> Any:
        app = self.app
        text = app.provenance.methods_markdown(app.state.project)
        lines = [text, "", "## Analysis Tools", ""]
        for label, spec in ((s.label, s) for s in ANALYSIS_TOOLS.values()):
            lines.append(f"- **{label}** - {spec.description}")
        return self._dialog_shell(
            name,
            "Analysis Methods",
            [ui.markdown("\n".join(lines), id=f"dlg-{name}-markdown")],
            [self._dialog_button(name, "Close", "dialog.cancel")],
            size="lg",
        )

    def _dlg_log(self, name: str, data: dict[str, Any]) -> Any:
        from graphmatrix.gpui.preferences import config_dir

        log_dir = config_dir()
        content = [
            ui.text("Log and state folder:"),
            ui.code(str(log_dir), id=f"dlg-{name}-path"),
            ui.text(
                "Set GRAPHMATRIX_LOG_LEVEL=DEBUG for detailed logging. "
                "Project backups and autosave files live beside the project.",
                tone="secondary",
            ),
        ]
        return self._dialog_shell(
            name,
            "Open Log Folder",
            content,
            [self._dialog_button(name, "Close", "dialog.cancel")],
            size="md",
        )

    def _dlg_live(self, name: str, data: dict[str, Any]) -> Any:
        app = self.app
        books = [book.name for book in app.state.project.workbooks]
        book_options = [(name_, name_) for name_ in books] or [("", "(no workbook)")]
        content = [
            self._dpath(
                name,
                "path",
                "Live data file",
                str(data.get("path", "")),
                mode="open_file",
                filters=[
                    ("Data files", ["csv", "tsv", "txt", "dat", "log"]),
                    ("All files", ["*"]),
                ],
            ),
            ui.grid(
                [
                    self._dsel(
                        name,
                        "separator",
                        "Separator",
                        str(data.get("separator", "Comma (CSV)")),
                        [
                            (label, label)
                            for label in (
                                "Comma (CSV)",
                                "Tab (TSV)",
                                "Semicolon",
                                "Space",
                                "Pipe",
                            )
                        ],
                    ),
                    self._dsel(
                        name,
                        "book",
                        "Target workbook",
                        str(data.get("book", books[0] if books else "")),
                        book_options,
                    ),
                    self._dnum(
                        name,
                        "interval",
                        "Poll interval",
                        data.get("interval", 500),
                        minimum=50,
                        maximum=60_000,
                        step=50,
                        precision=0,
                        unit="ms",
                    ),
                ],
                columns=2,
                gap=8.0,
            ),
            ui.hstack(
                [
                    ui.spinner("Tailing")
                    if app._live_feeds
                    else ui.badge("Stopped", tone="neutral"),
                    ui.text(
                        app._live_status_text(),
                        id=f"dlg-{name}-status",
                        tone="secondary",
                    ),
                ],
                gap=8.0,
            ),
            ui.hstack(
                [
                    self._dialog_button(name, "Start", "dialog.secondary"),
                    self._dialog_button(name, "Stop All", "dialog.reset"),
                    self._dialog_button(name, "Preview First Rows", "dialog.preview"),
                ],
                gap=6.0,
            ),
        ]
        if data.get("_preview"):
            content.append(ui.code(str(data.get("_preview")), id=f"dlg-{name}-preview"))
        return self._dialog_shell(
            name,
            "Live Data",
            content,
            [self._dialog_button(name, "Close", "dialog.cancel")],
            size="lg",
        )

    def _dlg_batch_import(self, name: str, data: dict[str, Any]) -> Any:
        return self._dialog_shell(
            name,
            "Batch Import",
            [
                self._dpath(
                    name,
                    "directory",
                    "Folder of data files",
                    str(data.get("directory", "")),
                    mode="directory",
                    help="Every supported data file in the folder is imported in one undoable step.",
                ),
                self._dfield(
                    name,
                    "files",
                    "Extra files (comma-separated paths)",
                    data.get("files", ""),
                    placeholder="optional: path1.csv, path2.csv",
                ),
            ],
            [
                self._dialog_button(name, "Cancel", "dialog.cancel"),
                self._dialog_button(name, "Import", "dialog.confirm"),
            ],
            size="lg",
        )

    def _dlg_batch_analysis(self, name: str, data: dict[str, Any]) -> Any:
        return self._dialog_shell(
            name,
            "Batch Analysis (Recipe)",
            [
                self._dpath(
                    name,
                    "recipe",
                    "Recipe JSON",
                    str(data.get("recipe", "")),
                    mode="open_file",
                    filters=[
                        ("GraphMatrix recipe", ["json", "rsr"]),
                        ("All files", ["*"]),
                    ],
                ),
                self._dpath(
                    name,
                    "directory",
                    "Input data folder",
                    str(data.get("directory", "")),
                    mode="directory",
                ),
                self._dpath(
                    name,
                    "output_dir",
                    "Report / figure output folder",
                    str(data.get("output_dir", "")),
                    mode="directory",
                ),
            ],
            [
                self._dialog_button(name, "Cancel", "dialog.cancel"),
                self._dialog_button(name, "Run Batch", "dialog.confirm"),
            ],
            size="lg",
        )

    def _dlg_digitize(self, name: str, data: dict[str, Any]) -> Any:
        app = self.app
        content: list[Any] = [
            self._dpath(
                name,
                "image",
                "Plot image",
                str(data.get("image", "")),
                mode="open_file",
                filters=[
                    ("Images", ["png", "jpg", "jpeg", "tif", "tiff", "bmp"]),
                    ("All files", ["*"]),
                ],
            ),
            ui.text(
                "Calibration anchors: enter the pixel coordinate and data value of two "
                "points on each axis. Pixels start at the top-left of the image.",
                tone="secondary",
            ),
            ui.grid(
                [
                    self._dnum(
                        name,
                        "x1_px",
                        "X1 pixel",
                        data.get("x1_px", 0),
                        step=0.1,
                        precision=3,
                    ),
                    self._dnum(
                        name,
                        "x1_val",
                        "X1 value",
                        data.get("x1_val", 0),
                        step=0.1,
                        precision=6,
                    ),
                    self._dnum(
                        name,
                        "x2_px",
                        "X2 pixel",
                        data.get("x2_px", 100),
                        step=0.1,
                        precision=3,
                    ),
                    self._dnum(
                        name,
                        "x2_val",
                        "X2 value",
                        data.get("x2_val", 1),
                        step=0.1,
                        precision=6,
                    ),
                    self._dnum(
                        name,
                        "y1_px",
                        "Y1 pixel",
                        data.get("y1_px", 0),
                        step=0.1,
                        precision=3,
                    ),
                    self._dnum(
                        name,
                        "y1_val",
                        "Y1 value",
                        data.get("y1_val", 1),
                        step=0.1,
                        precision=6,
                    ),
                    self._dnum(
                        name,
                        "y2_px",
                        "Y2 pixel",
                        data.get("y2_px", 100),
                        step=0.1,
                        precision=3,
                    ),
                    self._dnum(
                        name,
                        "y2_val",
                        "Y2 value",
                        data.get("y2_val", 0),
                        step=0.1,
                        precision=6,
                    ),
                    self._dnum(
                        name,
                        "threshold",
                        "Darkness threshold",
                        data.get("threshold", 0.5),
                        minimum=0.0,
                        maximum=1.0,
                        step=0.01,
                        precision=3,
                    ),
                    self._dnum(
                        name,
                        "tolerance",
                        "Colour tolerance",
                        data.get("tolerance", 0.12),
                        minimum=0.0,
                        maximum=1.0,
                        step=0.01,
                        precision=3,
                    ),
                    self._dnum(
                        name,
                        "x_start",
                        "X start (optional)",
                        data.get("x_start", ""),
                        step=0.1,
                        precision=4,
                        allow_blank=True,
                        placeholder="auto",
                    ),
                    self._dnum(
                        name,
                        "x_end",
                        "X end (optional)",
                        data.get("x_end", ""),
                        step=0.1,
                        precision=4,
                        allow_blank=True,
                        placeholder="auto",
                    ),
                    self._dfield(
                        name,
                        "color",
                        "Isolate colour (hex, optional)",
                        data.get("color", ""),
                    ),
                    self._dsel(
                        name,
                        "aggregate",
                        "Aggregate",
                        str(data.get("aggregate", "median")),
                        [
                            ("median", "Median"),
                            ("mean", "Mean"),
                            ("top", "Top"),
                            ("bottom", "Bottom"),
                        ],
                    ),
                    self._dsel(
                        name,
                        "x_scale",
                        "X axis scale",
                        str(data.get("x_scale", "linear")),
                        [("linear", "Linear"), ("log", "Log")],
                    ),
                    self._dsel(
                        name,
                        "y_scale",
                        "Y axis scale",
                        str(data.get("y_scale", "linear")),
                        [("linear", "Linear"), ("log", "Log")],
                    ),
                    self._dcheck(
                        name,
                        "invert",
                        "Light trace on dark background",
                        bool(data.get("invert", False)),
                    ),
                    self._dcheck(
                        name,
                        "plot",
                        "Plot on active graph after extracting",
                        bool(data.get("plot", True)),
                    ),
                ],
                columns=2,
                gap=8.0,
            ),
        ]
        result = app.dialog_result
        if result is not None:
            content.extend(
                [
                    ui.divider(),
                    ui.heading("Digitized Curve", level=3),
                    *app._result_nodes(result, prefix="dlg-digitize"),
                ]
            )
        footer = [
            self._dialog_button(name, "Close", "dialog.cancel"),
            self._dialog_button(name, "Extract", "dialog.confirm"),
        ]
        return self._dialog_shell(
            name, "Digitize Curve from Image", content, footer, size="lg"
        )

    def _dlg_add_plot(self, name: str, data: dict[str, Any]) -> Any:
        app = self.app
        fields = app._add_plot_fields()
        sheet_source = str(
            data.get("sheet")
            or fields.get("sheet")
            or app.state.active_sheet
            or app._first_sheet_source()
        )
        columns = app._columns_for(sheet_source)
        if not columns:
            columns = app._all_column_pairs()
        x_default = fields.get("x") or next(
            (c for c in columns if c.upper().startswith("X")),
            columns[0] if columns else "",
        )
        y_default = fields.get("y") or next(
            (c for c in columns if c.upper().startswith("Y") and c != x_default),
            columns[1] if len(columns) > 1 else (columns[0] if columns else ""),
        )
        options = app._sheet_options()
        content = [
            _grid(
                [
                    self._dsel(
                        name,
                        "sheet",
                        "Source sheet",
                        sheet_source,
                        options,
                        action="ui.dialog_add_plot_sheet",
                    ),
                    self._dsel(
                        name,
                        "style",
                        "Plot style",
                        str(fields.get("style", PlotStyle.LINE_SYMBOL.value)),
                        PLOT_STYLE_OPTIONS,
                        action="ui.dialog_add_plot_style",
                    ),
                    self._dsel(
                        name,
                        "x",
                        "X column",
                        str(x_default),
                        [(c, c) for c in columns] or [("", "(no columns)")],
                        action="ui.dialog_add_plot_x",
                    ),
                    self._dsel(
                        name,
                        "y",
                        "Y column",
                        str(y_default),
                        [(c, c) for c in columns] or [("", "(no columns)")],
                        action="ui.dialog_add_plot_y",
                    ),
                    self._dfield(
                        name, "legend", "Legend", str(data.get("legend", y_default))
                    ),
                    self._dsel(
                        name,
                        "y_axis",
                        "Y axis",
                        str(data.get("y_axis", "left")),
                        [("left", "Left"), ("right", "Right (secondary)")],
                    ),
                    self._dfield(
                        name,
                        "yerr",
                        "Y error column (optional)",
                        str(data.get("yerr", "")),
                    ),
                    self._dfield(
                        name,
                        "z",
                        "Z / colour column (optional)",
                        str(data.get("z", "")),
                    ),
                    self._dcheck(
                        name,
                        "all_y",
                        "Plot every Y column",
                        bool(data.get("all_y", False)),
                    ),
                ],
                columns=2,
            )
        ]
        return self._dialog_shell(
            name,
            "Add Plot",
            content,
            [
                self._dialog_button(name, "Cancel", "dialog.cancel"),
                self._dialog_button(name, "Add Plot", "dialog.confirm"),
            ],
            size="lg",
        )

    def _dlg_analysis(self, name: str, data: dict[str, Any]) -> Any:
        app = self.app
        tool = str(data.get("tool") or app.analysis_tool)
        spec = ANALYSIS_TOOLS.get(tool)
        if spec is None:
            return self._dialog_shell(name, "Analysis", [], [])
        sheet_source = str(
            data.get("sheet") or app.state.active_sheet or app._first_sheet_source()
        )
        columns = app._columns_for(sheet_source)
        values = app._analysis_values(tool, sheet_source, columns)
        options = app._sheet_options()
        column_options = {
            "x": [(c, c) for c in columns],
            "y": [(c, c) for c in columns],
            "yerr": [("", "(none)"), *[(c, c) for c in columns]],
            "a": [(c, c) for c in columns],
            "b": [("", "(none)"), *[(c, c) for c in columns]],
        }
        fields = spec.to_nodes(
            values=values, sheet_options=options, column_options=column_options
        )
        fields = [self._prefix_node(node, f"dlg-{name}-") for node in fields]
        content = [
            ui.text(spec.description, tone="secondary"),
            _grid(fields, columns=2)
            if fields
            else ui.text("This tool needs no inputs.", tone="secondary"),
        ]
        result = (
            app.dialog_result if app.dialog_result is not None else app.analysis_result
        )
        if result is not None:
            content.extend(
                [ui.divider(), *app._result_nodes(result, prefix="dlg-analysis")]
            )
        return self._dialog_shell(
            name,
            spec.label,
            content,
            [
                self._dialog_button(name, "Close", "dialog.cancel"),
                self._dialog_button(name, spec.submit_label, "dialog.confirm"),
            ],
            size="lg",
        )

    def _dlg_rename(self, name: str, data: dict[str, Any]) -> Any:
        return self._dialog_shell(
            name,
            "Rename",
            [
                self._dfield(
                    name,
                    "name",
                    "New name",
                    str(data.get("name", "")),
                    placeholder="Name",
                )
            ],
            [
                self._dialog_button(name, "Cancel", "dialog.cancel"),
                self._dialog_button(name, "Rename", "dialog.confirm"),
            ],
            size="sm",
        )

    def _dlg_confirm_delete_data(self, name: str, data: dict[str, Any]) -> Any:
        users = ", ".join(data.get("users", []))
        message = (
            f"{data.get('label', 'This data')} is used by graph(s): {users}. "
            "Delete it and leave those plots without data? Undo restores both."
        )
        return ui.confirm_dialog(
            id=f"dlg-{name}",
            title="Data in use",
            message=message,
            variant="warning",
            confirm_label="Delete",
            cancel_label="Cancel",
            confirm_action="dialog.confirm",
            cancel_action="dialog.cancel",
        )

    def _dlg_confirm_discard(self, name: str, data: dict[str, Any]) -> Any:
        action = str(data.get("action", "new"))
        if action == "open":
            message = (
                f"Open {data.get('path', 'another project')} and discard unsaved "
                "changes in the current project?"
            )
        else:
            message = "Create a new project and discard unsaved changes?"
        return ui.confirm_dialog(
            id=f"dlg-{name}",
            title="Unsaved changes",
            message=message,
            variant="warning",
            confirm_label="Discard",
            cancel_label="Cancel",
            confirm_action="dialog.confirm",
            cancel_action="dialog.cancel",
        )

    def _dlg_versions(self, name: str, data: dict[str, Any]) -> Any:
        app = self.app
        versions = app.state.project.versions
        rows: list[Any] = [
            self._dfield(
                name, "version_name", "New version name", data.get("version_name", "")
            ),
            self._dfield(name, "version_note", "Note", data.get("version_note", "")),
            ui.hstack(
                [self._dialog_button(name, "Create Version", "dialog.secondary")],
                gap=6.0,
            ),
            ui.divider(),
        ]
        if not versions:
            rows.append(
                ui.empty_state(
                    "No saved versions yet",
                    description="Create a named version to snapshot the current project.",
                )
            )
        for version in versions:
            name_text = str(version.get("name", ""))
            created = str(version.get("created", ""))
            note = str(version.get("note", ""))
            rows.append(
                ui.hstack(
                    [
                        ui.text(
                            f"{name_text} - {created}" + (f" - {note}" if note else "")
                        ),
                        ui.button(
                            "Restore",
                            id=f"dlg-{name}-restore-{name_text}",
                            action=f"ui.version_restore:{name_text}",
                        ),
                        ui.button(
                            "Delete",
                            id=f"dlg-{name}-delete-{name_text}",
                            action=f"ui.version_delete:{name_text}",
                        ),
                    ],
                    gap=6.0,
                )
            )
        return self._dialog_shell(
            name,
            "Project Versions",
            rows,
            [self._dialog_button(name, "Close", "dialog.cancel")],
            size="lg",
        )

    def _dlg_theme(self, name: str, data: dict[str, Any]) -> Any:
        app = self.app
        options = [
            (tid, tid.replace("-", " ").title()) for tid in sorted(app._theme_ids())
        ]
        return self._dialog_shell(
            name,
            "Theme",
            [
                self._dsel(
                    name,
                    "theme",
                    "Application theme",
                    str(app.state.app_theme),
                    options,
                )
            ],
            [
                self._dialog_button(name, "Cancel", "dialog.cancel"),
                self._dialog_button(name, "Apply", "dialog.confirm"),
            ],
            size="sm",
        )

    def _dlg_graph_type(self, name: str, data: dict[str, Any]) -> Any:
        app = self.app
        graph = app.state.active_graph
        current = graph.graph_type if graph else GraphType.SIMPLE.value
        cards = [
            ui.selectable_card(
                GRAPH_TYPE_LABELS[gtype.value],
                description=GRAPH_TYPE_DESCRIPTIONS.get(gtype.value, ""),
                selected=current == gtype.value,
                disabled=graph is None,
                id=f"dlg-{name}-type-{gtype.value}",
                action=f"ui.set_graph_type:{gtype.value}",
            )
            for gtype in GRAPH_TYPES
        ]
        return self._dialog_shell(
            name,
            "Graph Type",
            [_grid(cards, columns=2)],
            [self._dialog_button(name, "Close", "dialog.cancel")],
            size="md",
        )

    def _dlg_journal(self, name: str, data: dict[str, Any]) -> Any:
        app = self.app
        graph = app.state.active_graph
        current = graph.journal_preset if graph else ""
        cards: list[Any] = []
        for preset_name in journal_names():
            spec = journal_preset(preset_name)
            description = (
                f"{spec['width_mm']:g} x {spec['height_mm']:g} mm · "
                f"{spec['dpi']:g} DPI · base {spec['font_pt']:g} pt"
            )
            if preset_name == "Default":
                description = "Screen-oriented default dimensions · " + description
            cards.append(
                ui.selectable_card(
                    preset_name if preset_name != "Default" else "Default (screen)",
                    description=description,
                    selected=current == preset_name
                    or (not current and preset_name == "Default"),
                    disabled=graph is None,
                    id=f"dlg-{name}-preset-{preset_name.lower().replace(' ', '-')}",
                    action=f"graph.journal:{preset_name}",
                )
            )
        return self._dialog_shell(
            name,
            "Journal Preset",
            [_grid(cards, columns=2)],
            [self._dialog_button(name, "Close", "dialog.cancel")],
            size="lg",
        )

    def _dlg_palette_info(self, name: str, data: dict[str, Any]) -> Any:
        from graphmatrix.core.plot_themes import DEFAULT_PALETTE

        content = [
            ui.text("Series colours follow the active plot theme and this cycle:"),
            ui.hstack(
                [
                    ui.badge(color, tone="neutral", id=f"dlg-{name}-swatch-{index}")
                    for index, color in enumerate(DEFAULT_PALETTE)
                ],
                gap=4.0,
            ),
            ui.text(
                "Per-plot colours can be set in the Selection inspector; plot themes "
                "are chosen from the Graph menu or Figure inspector.",
                tone="secondary",
            ),
        ]
        return self._dialog_shell(
            name,
            "Plot Colour Palette",
            content,
            [self._dialog_button(name, "Close", "dialog.cancel")],
            size="md",
        )

    def _dlg_console(self, name: str, data: dict[str, Any]) -> Any:
        app = self.app
        runtime = app.console_runtime
        transcript = runtime.transcript if runtime is not None else ""
        content = [
            ui.code(
                transcript or "Console output appears here.", id=f"dlg-{name}-output"
            ),
            ui.hstack(
                [
                    ui.text_input(
                        id=f"dlg-{name}-input",
                        label=">>>",
                        value=app.console_input,
                        action="ui.console_input",
                        commit_action="ui.console_run",
                        width=520.0,
                    ),
                    ui.button("Run", id=f"dlg-{name}-run", action="ui.console_run"),
                    ui.button(
                        "Clear", id=f"dlg-{name}-clear", action="ui.console_clear"
                    ),
                ],
                gap=6.0,
            ),
        ]
        return self._dialog_shell(
            name,
            "Python Console",
            content,
            [self._dialog_button(name, "Close", "dialog.cancel")],
            size="lg",
        )

    def _dlg_save_macro(self, name: str, data: dict[str, Any]) -> Any:
        default = str(data.get("path") or "macro.py")
        return self._dialog_shell(
            name,
            "Save Recorded Macro",
            [
                self._dpath(
                    name,
                    "path",
                    "Python file",
                    default,
                    mode="save_file",
                    filters=[("Python", ["py"])],
                ),
                ui.text(
                    f"Recorded steps: {self.app.recorder.count}",
                    tone="secondary",
                ),
            ],
            [
                self._dialog_button(name, "Cancel", "dialog.cancel"),
                self._dialog_button(name, "Save", "dialog.confirm"),
            ],
            size="md",
        )

    def _dlg_run_script(self, name: str, data: dict[str, Any]) -> Any:
        return self._dialog_shell(
            name,
            "Run Script",
            [
                self._dpath(
                    name,
                    "path",
                    "Script file",
                    str(data.get("path", "")),
                    mode="open_file",
                    filters=[("Python", ["py"]), ("All files", ["*"])],
                    help="Runs Python against the current project. It can change or delete data.",
                )
            ],
            [
                self._dialog_button(name, "Cancel", "dialog.cancel"),
                self._dialog_button(name, "Run Script", "dialog.confirm"),
            ],
            size="md",
        )

    def _dlg_formula(self, name: str, data: dict[str, Any]) -> Any:
        preview = data.get("_preview", "")
        content = [
            ui.text(
                "Reference columns by name and use numpy functions, e.g. sin(X1) + 2.",
                tone="secondary",
            ),
            self._dfield(
                name,
                "formula",
                "Column formula",
                data.get("formula", ""),
                placeholder="e.g. Y1 * exp(-X1 / 3)",
            ),
        ]
        if preview:
            content.append(ui.alert(preview, id=f"dlg-{name}-preview", variant="info"))
        return self._dialog_shell(
            name,
            "Set Column Formula",
            content,
            [
                self._dialog_button(name, "Cancel", "dialog.cancel"),
                self._dialog_button(name, "Apply", "dialog.confirm"),
            ],
            size="md",
        )

    def _dlg_fill_column(self, name: str, data: dict[str, Any]) -> Any:
        preview = data.get("_preview", "")
        content = [
            ui.text(
                "Generates values from start to stop (included) by step, then applies "
                "an expression of x. Example: 0 / 10 / 1 with x**2.",
                tone="secondary",
            ),
            _grid(
                [
                    self._dnum(
                        name,
                        "start",
                        "Start",
                        data.get("start", 0),
                        step=1.0,
                        precision=4,
                    ),
                    self._dnum(
                        name,
                        "stop",
                        "Stop (included)",
                        data.get("stop", 10),
                        step=1.0,
                        precision=4,
                    ),
                    self._dnum(
                        name,
                        "step",
                        "Step",
                        data.get("step", 1),
                        step=1.0,
                        precision=4,
                    ),
                    self._dfield(
                        name,
                        "expression",
                        "Expression of x",
                        data.get("expression", "x"),
                    ),
                ],
                columns=2,
            ),
        ]
        if preview:
            content.append(ui.alert(preview, id=f"dlg-{name}-preview", variant="info"))
        return self._dialog_shell(
            name,
            "Fill Column with Values",
            content,
            [
                self._dialog_button(name, "Cancel", "dialog.cancel"),
                self._dialog_button(name, "Fill", "dialog.confirm"),
            ],
            size="md",
        )

    def _dlg_timeline(self, name: str, data: dict[str, Any]) -> Any:
        commands = self.app.state.commands
        items, current, _active_ids = self.timeline_items()
        history: Any
        if items:
            history = ui.list_view(
                items,
                id=f"dlg-{name}-timeline",
                selected=str(current.id) if current is not None else None,
                select_action="ui.timeline_goto",
            )
        else:
            history = ui.empty_state(
                "No history yet",
                description="Make an edit to start the undo timeline.",
            )
        content = [
            ui.hstack(
                [
                    ui.badge(f"Step {commands.current_id}", tone="info"),
                    ui.badge(f"{len(commands.timeline) - 1} steps", tone="neutral"),
                ],
                gap=6.0,
            ),
            ui.text(
                f"Last action: {commands.last_change}",
                tone="secondary",
            ),
            ui.text(
                "Click any earlier step to return the project to that state and "
                "branch from there.",
                tone="secondary",
            ),
            history,
        ]
        return self._dialog_shell(
            name,
            "Undo Timeline",
            content,
            [
                self._dialog_button(name, "Undo", "ui.undo"),
                self._dialog_button(name, "Redo", "ui.redo"),
                self._dialog_button(name, "Close", "dialog.cancel"),
            ],
            size="lg",
        )

    def _dlg_color(self, name: str, data: dict[str, Any]) -> Any:
        label = str(data.get("label") or "Colour")
        value = _normalise_hex(data.get("value"), "#000000")
        return self._dialog_shell(
            name,
            "Pick Colour",
            [
                ui.text(
                    f"Choose {label.lower()} for the selected item.",
                    tone="secondary",
                ),
                ui.color_picker(
                    id=f"dlg-{name}-picker",
                    label=label,
                    value=value,
                    action="ui.color_dialog_value",
                ),
                ui.text(
                    f"Hex value: {value}",
                    id=f"dlg-{name}-hex",
                    tone="secondary",
                ),
            ],
            [
                self._dialog_button(name, "Cancel", "dialog.cancel"),
                self._dialog_button(name, "Apply", "dialog.confirm"),
            ],
            size="md",
        )

    def _dlg_error(self, name: str, data: dict[str, Any]) -> Any:
        return self._dialog_shell(
            name,
            str(data.get("title", "Error")),
            [ui.text(str(data.get("message", "")), tone="primary")],
            [self._dialog_button(name, "Close", "dialog.cancel")],
            size="md",
        )


__all__ = [
    "CMAP_OPTIONS",
    "COLUMN_TYPE_OPTIONS",
    "INSPECTOR_WIDTH",
    "PLOT_STYLE_OPTIONS",
    "SCENE_HEIGHT",
    "SCENE_WIDTH",
    "SECTION_IDS",
    "SECTION_LABELS",
    "SECTION_MENUBAR_ID",
    "SECTION_MENU_ID",
    "SECTION_PREFIX",
    "SECTION_ROOT_ID",
    "SECTION_STATUS_ID",
    "SECTION_TOOLBAR_ID",
    "WORKSHEET_HEIGHT",
    "WORKSHEET_WIDTH",
    "DesktopViews",
]
