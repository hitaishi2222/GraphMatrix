"""The main application window: docks, tabs, menus, and workflow wiring."""

from __future__ import annotations

import copy
import sys
import traceback
from pathlib import Path

import numpy as np
from PySide6.QtCore import QFileSystemWatcher, QSize, Qt, QTimer, QUrl, Signal, qVersion
from PySide6.QtGui import QDesktopServices, QFont, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLayout,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTabBar,
    QTabWidget,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from graphmatrix.core.analysis.descriptive import batch_summary
from graphmatrix.core.code_export import project_to_script
from graphmatrix.core.commands import (
    AddAnnotationCommand,
    AddColumnCommand,
    AddGraphCommand,
    AddPlotCommand,
    AddWorkbookCommand,
    AddWorksheetCommand,
    ApplyJournalPresetCommand,
    CommandStack,
    MacroCommand,
    RemoveColumnCommand,
    RemoveGraphCommand,
    RemoveWorkbookCommand,
    RemoveWorksheetCommand,
    RenameColumnCommand,
    RenameCommand,
    RenameWorkbookCommand,
    RenameWorksheetCommand,
    SetAttributesCommand,
    SetCellValueCommand,
    SetGraphTypeCommand,
)
from graphmatrix.core.instance import (
    register as register_instance,
)
from graphmatrix.core.instance import (
    unregister as unregister_instance,
)
from graphmatrix.core.io import export_delimited, import_file, supported_extensions
from graphmatrix.core.io.export import export_graph
from graphmatrix.core.journals import journal_names
from graphmatrix.core.model import (
    GRAPH_TYPE_LABELS,
    GRAPH_TYPES,
    Annotation,
    Column,
    ColumnType,
    Graph,
    GraphType,
    Layer,
    PlotSpec,
    Project,
    Workbook,
    Worksheet,
    graph_type_label,
    next_annotation_position,
)
from graphmatrix.core.plotting import make_default_graph, make_plot_for_column
from graphmatrix.core.provenance import ProvenanceLog
from graphmatrix.core.report import export_analysis_bundle
from graphmatrix.core.scripting.record import MacroRecorder
from graphmatrix.core.templates import apply_template, load_template, save_template
from graphmatrix.log import get_logger
from graphmatrix.ui import recent
from graphmatrix.ui.actions import ActionRegistry
from graphmatrix.ui.analysis_dialogs import (
    AnalysisResultDialog,
    DeconvolutionDialog,
    DescriptiveDialog,
    FitDialog,
    PeaksDialog,
    RegressionDialog,
    SignalDialog,
    SlopeDialog,
    StatisticsDialog,
)
from graphmatrix.ui.brushing import BrushSelection
from graphmatrix.ui.command_palette import CommandPalette
from graphmatrix.ui.console import ConsoleView
from graphmatrix.ui.digitize_dialog import DigitizeDialog
from graphmatrix.ui.graph_view import GraphView
from graphmatrix.ui.icons import ui_icon
from graphmatrix.ui.live_dialog import LiveController
from graphmatrix.ui.menus import register_actions
from graphmatrix.ui.project_panel import ProjectPanel
from graphmatrix.ui.properties_panel import PropertiesPanel
from graphmatrix.ui.theme import (
    apply_theme,
    current_preset,
    load_saved_preset,
    presets,
    save_preset,
)
from graphmatrix.ui.theme import (
    colors as theme_colors,
)
from graphmatrix.ui.timeline_panel import TimelinePanel
from graphmatrix.ui.widgets import sheet_has_data, sheet_label
from graphmatrix.ui.worksheet_view import WorksheetView

log = get_logger(__name__)

APP_TITLE = "GraphMatrix"
PROJECT_FILTER = "GraphMatrix Project (*.rsproj);;All Files (*)"
GRAPH_FILTER = (
    "PDF (*.pdf);;SVG (*.svg);;EPS (*.eps);;PNG (*.png);;TIFF (*.tif);;"
    "JPEG (*.jpg);;All Files (*)"
)

#: File-dialog filter per export format.
_EXPORT_FILTERS = {
    "pdf": "PDF (*.pdf)",
    "svg": "SVG (*.svg)",
    "eps": "EPS (*.eps)",
    "png": "PNG (*.png)",
    "tif": "TIFF (*.tif)",
    "jpg": "JPEG (*.jpg)",
}

_DATA_FILTER = (
    "Data files ("
    + " ".join(f"*{e}" for e in supported_extensions())
    + ");;All Files (*)"
)

_EXPORT_SUFFIXES = {".pdf", ".svg", ".eps", ".png", ".tif", ".tiff", ".jpg", ".jpeg"}

#: The tab close button: a bare cross with room to breathe, no badge behind
#: it. Lives here because Qt re-creates the button whenever tabs become
#: closable again, so the style has to be re-applied from code, not from QSS
#: alone (a ``QTabBar::close-button`` rule can not set an icon).
TAB_CLOSE_QSS = """
QAbstractButton {
    background: transparent;
    border: none;
    padding: 4px;
    margin-left: 4px;
    border-radius: 4px;
}
QAbstractButton:hover { background: palette(mid); }
"""

#: Editable graph layout rows in the Properties inspector: displayed key ->
#: (Graph attribute, value caster).
_GRAPH_PROPERTY_CASTS = {
    "Grid rows": ("layout_rows", int),
    "Grid cols": ("layout_cols", int),
    "Panel gap X (%)": ("panel_gap_x", float),
    "Panel gap Y (%)": ("panel_gap_y", float),
    "Y delta": ("y_delta", float),
    "Band pitch": ("stack_offset", float),
}


#: Icon for every graph layout template, shown on the toolbar buttons.
_GRAPH_TYPE_ICONS = {
    "simple": "graph-simple",
    "stack": "graph-stack",
    "stack-line": "graph-stack-line",
    "double-y": "graph-double-y",
    "x-twin": "graph-x-twin",
    "grid": "graph-grid",
}

#: Icon (see :mod:`graphmatrix.ui.icons`) for every action that can appear on
#: the toolbar or in a dialog button bar.
_ACTION_ICONS = {
    "file.new": "file-plus",
    "file.open": "folder-open",
    "file.save": "save",
    "file.import": "upload",
    "edit.undo": "undo",
    "edit.redo": "redo",
    "edit.timeline": "history",
    "data.add_workbook": "book-plus",
    "data.add_worksheet": "table",
    "data.add_graph": "line-chart",
    "data.sample": "flask",
    "analyze.fit": "sigma",
    "export.graph": "download",
    "export.all_graphs": "download",
    "export.sheet": "download",
    "tools.palette": "command",
    "tools.console": "terminal",
    "view.preferences": "settings",
    "help.shortcuts": "keyboard",
    "help.about": "palette",
}

#: Shorter labels for the toolbar. The menu keeps the full wording ("New
#: Project"), the toolbar says "New" so that the whole row fits on a laptop
#: screen without hiding the graph controls behind an overflow arrow.
_ACTION_SHORT_TEXT = {
    "file.new": "New",
    "file.open": "Open",
    "file.save": "Save",
    "file.import": "Import",
    "export.graph": "Export",
    "edit.undo": "Undo",
    "edit.redo": "Redo",
    "data.add_workbook": "Workbook",
    "data.add_worksheet": "Worksheet",
    "data.add_graph": "Graph",
    "data.sample": "Sample",
    "analyze.fit": "Fit",
}

#: Secondary toolbar actions stay icon-only so the row fits a 1366-wide
#: laptop on every platform; their tooltips carry the labels.
_TOOLBAR_ICON_ONLY = {
    "edit.undo",
    "edit.redo",
    "data.add_workbook",
    "data.add_worksheet",
    "data.add_graph",
    "data.sample",
    "analyze.fit",
}


def _normalized_export_path(path: str, default: str = "pdf") -> str:
    """Give ``path`` a supported export extension, defaulting to ``.pdf``.

    Guards against a stray extension typed under the "All Files" filter (e.g.
    ``figure.bmp``), which would otherwise make matplotlib raise. A name
    without an extension gets the format that was chosen in the export
    dialog.
    """
    suffix = Path(path).suffix.lower()
    if suffix in _EXPORT_SUFFIXES:
        return path
    if suffix:
        return str(Path(path).with_suffix(f".{default}"))
    return path + f".{default}"


class ExportGraphDialog(QDialog):
    def __init__(self, parent=None, graph: Graph | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Export Graph")
        from graphmatrix.ui import preferences

        self.width = QDoubleSpinBox()
        self.width.setRange(10, 500)
        self.width.setValue(float(preferences.get("export/width_mm", 100.0)))
        self.width.setSuffix(" mm")
        self.height = QDoubleSpinBox()
        self.height.setRange(10, 500)
        self.height.setValue(float(preferences.get("export/height_mm", 75.0)))
        self.height.setSuffix(" mm")
        self.dpi = QSpinBox()
        self.dpi.setRange(72, 1200)
        self.dpi.setValue(int(preferences.get("export/dpi", 300)))
        self.format = QComboBox()
        preferred = str(preferences.get("export/format", "pdf"))
        for fmt in ("pdf", "svg", "eps", "png", "tif", "jpg"):
            self.format.addItem(fmt, fmt)
        index = self.format.findData(preferred)
        if index >= 0:
            self.format.setCurrentIndex(index)
        self.format.setToolTip(
            "File format of the export. PDF and SVG keep vector text; "
            "PNG/TIFF/JPEG are raster images."
        )
        self.transparent = QCheckBox("Transparent background")
        self.white_background = QCheckBox("White background (print)")
        self.white_background.setToolTip(
            "Draw the figure on white paper with black ink, whatever the "
            "application theme looks like. Use this for papers and journals."
        )
        self.match_screen = QCheckBox("Match on-screen proportions")
        self.match_screen.setChecked(True)
        self.match_screen.setToolTip(
            "Use the proportions of the figure on screen and scale the "
            "typography, line widths and markers accordingly, so the file "
            "looks exactly like the preview. Turn it off for print-sized "
            "figures with standard (point-sized) typography."
        )
        form = QFormLayout()
        form.addRow("Format:", self.format)
        form.addRow("Width:", self.width)
        form.addRow("Height:", self.height)
        form.addRow("DPI:", self.dpi)
        form.addRow(self.transparent)
        form.addRow(self.white_background)
        form.addRow(self.match_screen)
        # Off by default: a figure without grid lines is what a journal wants,
        # and the canvas toggle is the way to see them while working.
        self.grid = QCheckBox("Grid lines")
        self.grid.setToolTip(
            "Draw the axis grid lines in the exported figure. Off by default, "
            "and it starts from the state of the figure on screen."
        )
        self.grid.setChecked(bool(getattr(graph, "show_grid", False)))
        form.addRow(self.grid)

        # One-click aspect-ratio presets.
        ratio_row = QHBoxLayout()
        ratio_row.addWidget(QLabel("Ratio:"))
        for label, ratio in (
            ("1:1", 1.0),
            ("4:3", 4 / 3),
            ("3:2", 1.5),
            ("16:9", 16 / 9),
            ("Golden", 1.618),
        ):
            btn = QPushButton(label)
            btn.clicked.connect(lambda _checked=False, r=ratio: self._apply_ratio(r))
            ratio_row.addWidget(btn)
        ratio_row.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addLayout(ratio_row)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _apply_ratio(self, ratio: float) -> None:
        width = self.width.value()
        self.height.setValue(round(width / ratio, 2))


class WelcomePanel(QWidget):
    """The first thing an empty project shows: what to do next.

    A blank canvas says nothing; this page offers the four actions that
    start a session (import data, add sample data, add a graph, open a
    project) and lists the shortcuts worth knowing.
    """

    #: emitted with the path of a recent project the user clicked
    recent_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("welcomePanel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 40, 40, 40)
        layout.setSpacing(10)

        title = QLabel("GraphMatrix")
        title.setStyleSheet("font-size: 22pt; font-weight: 600;")
        subtitle = QLabel(
            "Scientific data analysis and graphing. Start with a data file, "
            "a sample dataset, or an empty graph."
        )
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet(f"color: {theme_colors()['muted']};")
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addSpacing(16)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.import_button = QPushButton("Import Data…")
        self.import_button.setToolTip("Import a CSV, Excel, Parquet or HDF5 file")
        self.sample_button = QPushButton("Add Sample Data")
        self.sample_button.setToolTip("Fill the first worksheet with a sine curve")
        self.graph_button = QPushButton("Add Graph")
        self.open_button = QPushButton("Open Project…")
        self.palette_button = QPushButton("Command Palette…")
        self.palette_button.setToolTip("Run any command by name (Ctrl+Shift+P)")
        for button in (
            self.import_button,
            self.sample_button,
            self.graph_button,
            self.open_button,
            self.palette_button,
        ):
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        layout.addSpacing(20)

        # Recent projects: the fastest way back into yesterday's work, and the
        # only thing a blank start page cannot tell you.
        self.recent_title = QLabel("Recent projects")
        self.recent_title.setStyleSheet("font-weight: 600;")
        self._recent_layout = QVBoxLayout()
        self._recent_layout.setSpacing(2)
        self._recent_layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.recent_title)
        layout.addLayout(self._recent_layout)
        layout.addSpacing(18)
        self.recent_title.hide()

        # The shortcuts worth knowing, as key chips: a wall of monospace text
        # is a wall nobody reads.
        hints_title = QLabel("Shortcuts")
        hints_title.setStyleSheet("font-weight: 600;")
        layout.addWidget(hints_title)
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(6)
        shortcuts = (
            ("Ctrl+N", "New project"),
            ("Ctrl+O", "Open project"),
            ("Ctrl+S", "Save project"),
            ("Ctrl+Z", "Undo"),
            ("Ctrl+Shift+P", "Command palette"),
            ("F1 / Ctrl+Shift+K", "All shortcuts"),
            ("F2", "Rename"),
            ("Ctrl+Alt+N / C", "Add row / column"),
        )
        for index, (key, description) in enumerate(shortcuts):
            row = index % 4
            column = (index // 4) * 2
            chip = QLabel(key)
            chip.setObjectName("keyChip")
            chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
            chip.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            grid.addWidget(chip, row, column)
            grid.addWidget(QLabel(description), row, column + 1)
        layout.addLayout(grid)
        layout.addStretch(1)

    def set_recent(self, entries: list[tuple[str, str]]) -> None:
        """Show ``(label, path)`` pairs; the whole block hides when empty."""
        while self._recent_layout.count():
            item = self._recent_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for label, path in entries:
            button = QPushButton(label)
            button.setObjectName("recentProject")
            button.setToolTip(path)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(
                lambda _checked=False, target=path: self.recent_requested.emit(target)
            )
            self._recent_layout.addWidget(button)
        self.recent_title.setVisible(bool(entries))


class MainWindow(QMainWindow):
    def __init__(self, project: Project | None = None) -> None:
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.resize(1440, 900)
        self.setMinimumSize(1024, 640)
        self.setAcceptDrops(True)
        # Built before the workspace so every tab change has somewhere to write.
        self._status_info = QLabel("")
        self._status_info.setObjectName("statusInfo")
        self.statusBar().addPermanentWidget(self._status_info)

        app = QApplication.instance()
        if app is not None and not app.styleSheet():
            apply_theme(app, preset=load_saved_preset())

        self.project: Project = project or Project()
        self.commands = CommandStack()
        self.registry = ActionRegistry(self)
        self.recorder = MacroRecorder(self.commands)
        self.provenance = ProvenanceLog()
        self.provenance.attach(self.commands)
        self._path: Path | None = None
        self._file_watcher = QFileSystemWatcher(self)
        self._file_watcher.fileChanged.connect(self._on_project_file_changed)
        self._reloading_from_disk = False
        #: (mtime, size) of the file as this window last wrote it.
        self._own_write: tuple[int, int] | None = None

        # Linked brushing: one shared row selection across sheet + graph tabs.
        self.brush = BrushSelection(self)
        self.brush.changed.connect(self._apply_brush)

        # Live / streaming data board (Tools → Live Data…).
        self.live = LiveController(self)
        self._dirty = False
        self.confirm_on_close = True
        self._views: dict[int, QWidget] = {}
        self._active_graph_view: GraphView | None = None
        self._plugins: list = []

        self._build_docks()
        self._build_central()
        register_actions(self)
        menus = self.registry.build_menus(
            self.menuBar(),
            order=[
                "File",
                "Edit",
                "Data",
                "Graph",
                "Analyze",
                "Export",
                "View",
                "Tools",
                "Help",
            ],
        )
        view_menu = menus.get("View")
        self._view_menu = view_menu
        if view_menu is not None:
            view_menu.addSeparator()
            for dock, label in (
                (self.dock_project, "Project Explorer"),
                (self.dock_properties, "Properties"),
                (self.dock_editor, "Graph Editor"),
                (self.dock_timeline, "Timeline"),
                (self.dock_console, "Python Console"),
            ):
                action = dock.toggleViewAction()
                action.setText(label)
                view_menu.addAction(action)
        self.plugins_menu = QMenu("Plugins", self)
        help_menu = menus.get("Help")
        if help_menu is not None:
            self.menuBar().insertMenu(help_menu.menuAction(), self.plugins_menu)
        else:
            self.menuBar().addMenu(self.plugins_menu)
        self._build_toolbar()
        self._action_tips = {
            aid: action.toolTip() for aid, action in self.registry.items()
        }
        # The Delete shortcut belongs to the tree only: pressing Del in a cell
        # must clear the cell, never delete the selected sheet.
        delete_action = self.registry.action("edit.delete")
        delete_action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.project_panel.tree.addAction(delete_action)
        self.statusBar().showMessage("Ready")
        self._welcome.recent_requested.connect(self._open_recent)
        # The Graph Editor edits the *open* graph: until one is open it would
        # be a permanently empty panel, so it appears with the first graph.
        self.dock_editor.hide()

        self.commands.subscribe(self._on_stack_changed)
        self._on_stack_changed()
        self._new_project(confirm=False)
        self._load_plugins()
        self._refresh_recent()
        self._update_availability()
        self._restore_layout()
        self._autosave_timer = QTimer(self)
        self._autosave_timer.timeout.connect(self._autosave)
        self._schedule_autosave()

    # ------------------------------------------------------------------ build
    def _build_docks(self) -> None:
        self.properties_panel = PropertiesPanel()
        self.properties_panel.rename_requested.connect(self._apply_rename)
        self.properties_panel.property_changed.connect(self._apply_property)

        # Right dock: object properties on top; below, tabs for the active
        # graph view's Plot panel and Axes editor (swapped per graph tab).
        self._plot_host = QWidget()
        self._plot_host_layout = QVBoxLayout(self._plot_host)
        self._plot_host_layout.setContentsMargins(2, 2, 2, 2)
        self._plot_host_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.axes_container = QWidget()
        self.axes_layout = QVBoxLayout(self.axes_container)
        self.axes_layout.setContentsMargins(2, 2, 2, 2)
        self.axes_layout.setSpacing(4)
        self.axes_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

        # Placeholders: without a graph open the two side panels would be
        # blank boxes with no hint of what they are for.
        self._plot_placeholder = QLabel(
            "Open a graph to edit its plots,\nreference lines and styles."
        )
        self._axes_placeholder = QLabel(
            "Open a graph to edit its axes:\nscales, labels, fonts and layout."
        )
        for label in (self._plot_placeholder, self._axes_placeholder):
            label.setWordWrap(True)
            label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            label.setContentsMargins(10, 12, 10, 10)
        self._plot_host_layout.addWidget(self._plot_placeholder)
        self.axes_layout.addWidget(self._axes_placeholder)

        self._graph_tabs = QTabWidget()
        self._graph_tabs.setDocumentMode(True)
        self._graph_tabs.addTab(self._scrollable(self._plot_host), "Plot")
        self._graph_tabs.addTab(self._scrollable(self.axes_container), "Axes")

        editor = QWidget()
        editor_layout = QVBoxLayout(editor)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        editor_layout.setSpacing(2)
        editor_layout.addWidget(self._graph_tabs, 1)

        # The right-hand column edits the open graph: its series and its axes.
        dock_editor = QDockWidget("Graph Editor", self)
        dock_editor.setObjectName("dock.editor")
        dock_editor.setWidget(editor)
        dock_editor.setMinimumWidth(320)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock_editor)
        self.dock_editor = dock_editor

        self.project_panel = ProjectPanel()
        self.project_panel.object_activated.connect(self._on_object_activated)
        self.project_panel.selection_changed.connect(self.properties_panel.show_object)
        self.project_panel.selection_changed.connect(self._on_tree_selection)
        self.project_panel.rename_requested.connect(self._action_rename_for)
        self.project_panel.delete_requested.connect(self._action_delete_object)
        self.project_panel.add_requested.connect(self._on_tree_add_requested)
        self.project_panel.graph_type_requested.connect(
            self._on_tree_graph_type_requested
        )
        dock_project = QDockWidget("Project Explorer", self)
        dock_project.setObjectName("dock.project")
        dock_project.setWidget(self.project_panel)
        dock_project.setAllowedAreas(
            Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea
        )
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, dock_project)
        self.dock_project = dock_project

        # The Property/Value table sits right under the Project Explorer: it
        # describes the object that is selected in the tree.
        dock_props = QDockWidget("Properties", self)
        dock_props.setObjectName("dock.properties")
        dock_props.setWidget(self.properties_panel)
        dock_props.setAllowedAreas(
            Qt.DockWidgetArea.LeftDockWidgetArea
            | Qt.DockWidgetArea.RightDockWidgetArea
            | Qt.DockWidgetArea.BottomDockWidgetArea
        )
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, dock_props)
        self.dock_properties = dock_props

        self.console = ConsoleView(self.project, self.commands)
        dock_console = QDockWidget("Python Console", self)
        dock_console.setObjectName("dock.console")
        dock_console.setWidget(self.console)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, dock_console)
        dock_console.hide()
        self.dock_console = dock_console

        # Branching history tree (View → Timeline; Edit → Timeline).
        self.timeline_panel = TimelinePanel(self.commands, self)
        dock_timeline = QDockWidget("Timeline", self)
        dock_timeline.setObjectName("dock.timeline")
        dock_timeline.setWidget(self.timeline_panel)
        dock_timeline.setAllowedAreas(
            Qt.DockWidgetArea.BottomDockWidgetArea
            | Qt.DockWidgetArea.LeftDockWidgetArea
            | Qt.DockWidgetArea.RightDockWidgetArea
        )
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, dock_timeline)
        dock_timeline.hide()
        self.dock_timeline = dock_timeline

        # Versions are exposed via a toolbar dropdown (see _build_toolbar).

    @staticmethod
    def _scrollable(widget: QWidget) -> QScrollArea:
        """Put a tall side panel in a scroll area so it never clips.

        At 1366x768 the plot properties alone need more height than the dock
        has; without this the form rows were squeezed until the text overlapped.
        """
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(widget)
        return area

    def _build_central(self) -> None:
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self._on_tab_closed)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.setCentralWidget(self.tabs)
        self._welcome = WelcomePanel(self)
        self._welcome.import_button.clicked.connect(self._action_import)
        self._welcome.sample_button.clicked.connect(self._action_sample_data)
        self._welcome.graph_button.clicked.connect(self._action_add_graph)
        self._welcome.open_button.clicked.connect(self._action_open)
        self._welcome.palette_button.clicked.connect(self._action_command_palette)

    def _polish_tab_close_buttons(self) -> None:
        """Give every tab a plain cross close button with room around it.

        The style paints its own badge behind a tab's close button (a red tile
        on some platforms) and a ``QTabBar::close-button`` QSS rule can not
        replace that pixmap, so the button is a plain tool button of our own.
        """
        bar = self.tabs.tabBar()
        for index in range(self.tabs.count()):
            view = self.tabs.widget(index)
            if view is self._welcome:
                continue
            button = QToolButton(bar)
            button.setIcon(ui_icon("x", 12))
            button.setIconSize(QSize(12, 12))
            button.setAutoRaise(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip("Close this tab")
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setStyleSheet(TAB_CLOSE_QSS)
            button.clicked.connect(lambda _=False, w=view: self._close_tab_widget(w))
            bar.setTabButton(index, QTabBar.ButtonPosition.RightSide, button)

    def _close_tab_widget(self, view: QWidget) -> None:
        """Close the tab that holds ``view`` (the tabs are movable: look it up)."""
        index = self.tabs.indexOf(view)
        if index >= 0:
            self._on_tab_closed(index)

    def _show_welcome(self) -> None:
        """Show the welcome page (only while nothing else is open)."""
        if self.tabs.count():
            return
        self.tabs.addTab(self._welcome, "Welcome")
        # The welcome page stays open until something else is opened.
        self.tabs.setTabsClosable(False)

    def _hide_welcome(self) -> None:
        for index in range(self.tabs.count()):
            if self.tabs.widget(index) is self._welcome:
                self.tabs.removeTab(index)
                break
        self.tabs.setTabsClosable(True)
        # Turning closable back on rebuilds the close buttons: re-style them.
        self._polish_tab_close_buttons()

    def _build_toolbar(self) -> None:
        toolbar = QToolBar("Main", self)
        toolbar.setObjectName("toolbar.main")
        toolbar.setMovable(False)
        # Icons carry the meaning, the label carries the words: a button that
        # only shows "＋" is a puzzle, a button that only shows a glyph is
        # only readable once you have learned the glyph.
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        toolbar.setIconSize(QSize(18, 18))
        self.addToolBar(toolbar)
        groups = (
            ("file.new", "file.open", "file.save", "file.import", "export.graph"),
            ("edit.undo", "edit.redo"),
            (
                "data.add_workbook",
                "data.add_worksheet",
                "data.add_graph",
                "data.sample",
            ),
        )
        for index, group in enumerate(groups):
            if index:
                toolbar.addSeparator()
            for action_id in group:
                self._decorate_action(action_id)
                toolbar.addAction(self.registry.action(action_id))

        toolbar.addSeparator()
        # The graph type is a property of the figure, so it belongs on the
        # figure's toolbar: one compact button showing the active template,
        # with the six templates in its menu. Six separate buttons did not fit
        # on a 1366-wide screen.
        self.graph_type_button = QToolButton()
        self.graph_type_button.setToolTip("Graph type: simple")
        self.graph_type_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.graph_type_button.setPopupMode(
            QToolButton.ToolButtonPopupMode.InstantPopup
        )
        self.graph_type_button.setMenu(self._graph_type_menu)
        for value, action in getattr(self, "_graph_type_actions", {}).items():
            name = _GRAPH_TYPE_ICONS.get(value)
            if name:
                action.setIcon(ui_icon(name))
        toolbar.addWidget(self.graph_type_button)

        toolbar.addSeparator()
        self._decorate_action("analyze.fit")
        toolbar.addAction(self.registry.action("analyze.fit"))

        toolbar.addSeparator()
        theme_button = QToolButton()
        theme_button.setText("Theme")
        theme_button.setIcon(ui_icon("palette"))
        theme_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        theme_button.setToolTip("Theme: switch the colour scheme")
        theme_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        theme_button.setMenu(self._theme_menu)
        toolbar.addWidget(theme_button)

        self._version_menu = QMenu("Version", self)
        version_button = QToolButton()
        version_button.setText("Version")
        version_button.setIcon(ui_icon("history"))
        version_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        version_button.setToolTip("Versions: manage project versions")
        version_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        version_button.setMenu(self._version_menu)
        toolbar.addWidget(version_button)
        self._version_button = version_button
        for action_id in _TOOLBAR_ICON_ONLY:
            button = toolbar.widgetForAction(self.registry.action(action_id))
            if isinstance(button, QToolButton):
                button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.toolbar = toolbar
        view_menu = getattr(self, "_view_menu", None)
        if view_menu is not None:
            view_menu.addSeparator()
            version_action = view_menu.addMenu(self._version_menu)
            version_action.setText("Project Versions")

    def _decorate_action(self, action_id: str, icon: str | None = None) -> None:
        """Give an action an icon and a tooltip that shows its shortcut.

        A toolbar button without its shortcut spelled out is a button the
        user has to try; the tooltip removes the guessing.
        """
        action = self.registry.action(action_id)
        name = icon or _ACTION_ICONS.get(action_id)
        if name:
            action.setIcon(ui_icon(name))
        short = _ACTION_SHORT_TEXT.get(action_id)
        if short:
            action.setIconText(short)
        shortcut = action.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
        if shortcut:
            tip = action.toolTip() or action.text()
            action.setToolTip(f"{tip} ({shortcut})")
            action.setStatusTip(tip)

    # ------------------------------------------------------------- project ops
    def _set_project(self, project: Project, path: Path | None) -> None:
        # Stop watching the previous file.
        if self._path is not None and self._path.exists():
            try:
                self._file_watcher.removePath(str(self._path))
            except Exception:
                log.debug("ignored exception", exc_info=True)
        self.project = project
        self._path = path
        if path is not None and path.exists():
            self._file_watcher.addPath(str(path))
        register_instance(path)
        # Tear down the old tabs/panels before clearing the command stack:
        # clear() notifies listeners that refresh open views, and stale graph
        # tabs from the previous project must not receive that notification.
        self._close_all_tabs()
        self.commands.clear()
        self.provenance.clear()
        self._refresh()
        # Nothing of the previous project may linger: a stale Properties row
        # reads as if that object were still open, and the Graph Editor would
        # edit a graph that no longer exists.
        self.project_panel.tree.clearSelection()
        self.properties_panel.show_object(None)
        self._update_status_info()
        if not project.graphs:
            self.dock_editor.hide()
        self.console.set_project(project)
        self._set_dirty(False)
        self._update_availability()

    def _on_project_file_changed(self, path: str) -> None:
        if self._reloading_from_disk:
            return
        if self._path is None or str(self._path) != path:
            return
        here = Path(path)
        if self._own_write is not None and self._file_stamp(here) == self._own_write:
            # This is our own save (an atomic replace), not an outside edit:
            # reloading would close the tabs the user is working in.
            self._watch_path(here)
            return
        if self._dirty:
            # Don't clobber unsaved work; warn once.
            self.statusBar().showMessage(
                "Project file changed on disk (unsaved changes kept)", 4000
            )
            return
        if not Path(path).exists():
            return
        self._reloading_from_disk = True
        try:
            project = Project.open(path)
            self._set_project(project, Path(path))
            self.statusBar().showMessage("Project reloaded from disk", 3000)
        except Exception as exc:  # noqa: BLE001
            self.statusBar().showMessage(f"Reload failed: {exc}", 4000)
        finally:
            self._reloading_from_disk = False
            # Re-arm watcher (some platforms drop the path after a change).
            if self._path is not None and self._path.exists():
                try:
                    self._file_watcher.addPath(str(self._path))
                except Exception:
                    log.debug("ignored exception", exc_info=True)

    @staticmethod
    def _file_stamp(path: Path) -> tuple[int, int] | None:
        """Mtime and size of a file, or ``None`` when it can not be read."""
        try:
            stat = path.stat()
        except OSError:
            return None
        return (stat.st_mtime_ns, stat.st_size)

    def _watch_path(self, path: Path) -> None:
        try:
            self._file_watcher.addPath(str(path))
        except Exception:
            log.debug("ignored exception", exc_info=True)

    def _refresh(self) -> None:
        self.project_panel.set_project(self.project)
        self._update_title()
        self._refresh_versions()

    def _update_title(self) -> None:
        mark = " *" if self._dirty else ""
        location = f"  —  {self._path}" if self._path else ""
        self.setWindowTitle(f"{self.project.name}{mark}{location}  —  {APP_TITLE}")

    def _refresh_versions(self) -> None:
        self._version_menu.clear()
        for version in getattr(self.project, "versions", []):
            name = version.get("name", "")
            action = self._version_menu.addAction(
                name,
                lambda _checked=False, n=name: self._action_restore_version_name(n),
            )
            action.setCheckable(False)
        self._version_menu.addSeparator()
        self._version_menu.addAction("New Version…", self._action_create_version)
        # Delete submenu
        delete_menu = self._version_menu.addMenu("Delete Version")
        for version in getattr(self.project, "versions", []):
            name = version.get("name", "")
            delete_menu.addAction(
                name, lambda _checked=False, n=name: self._action_delete_version_name(n)
            )

    def _action_create_version(self) -> None:
        name, ok = QInputDialog.getText(self, "New Version", "Version name:")
        if not ok or not name.strip():
            return
        note, _ = QInputDialog.getText(self, "New Version", "Note (optional):")
        try:
            self.project.create_version(name.strip(), note.strip())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Version", str(exc))
            return
        self._refresh_versions()
        self._mark_dirty()

    def _action_restore_version_name(self, name: str) -> None:
        if (
            QMessageBox.question(
                self,
                "Restore Version",
                f"Restore version {name!r}? Current changes will be replaced.",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            self.project.restore_version(name)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Version", str(exc))
            return
        self._refresh()
        self._mark_dirty()

    def _action_delete_version_name(self, name: str) -> None:
        if (
            QMessageBox.question(self, "Delete Version", f"Delete version {name!r}?")
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.project.delete_version(name)
        self._refresh_versions()
        self._mark_dirty()

    def _set_dirty(self, flag: bool) -> None:
        if flag != self._dirty:
            self._dirty = flag
            self._update_title()

    def _mark_dirty(self) -> None:
        self._set_dirty(True)

    def _confirm_discard(self) -> bool:
        if not self._dirty:
            return True
        result = QMessageBox.warning(
            self,
            "Unsaved changes",
            "The current project has unsaved changes.\nSave before continuing?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if result == QMessageBox.StandardButton.Save:
            return self._action_save()
        return result == QMessageBox.StandardButton.Discard

    def _new_project(self, *, confirm: bool = True) -> bool:
        if confirm and not self._confirm_discard():
            return False
        project = Project()
        book = project.add_workbook(Workbook("Book1"))
        book.add_sheet(Worksheet("Sheet1").populate_default_columns())
        self._set_project(project, path=None)
        self._show_welcome()
        return True

    def _action_new(self) -> None:
        self._new_project(confirm=True)

    def _action_open(self) -> None:
        if not self._confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Open Project", "", PROJECT_FILTER)
        if path:
            self._open_project_path(path)

    def _open_project_path(self, path, *, interactive: bool = True) -> None:
        path = Path(path)
        if not path.is_file():
            if not interactive:
                raise FileNotFoundError(f"project file not found: {path}")
            QMessageBox.critical(
                self,
                "Open failed",
                f"Could not open project:\nFile not found: {path}",
            )
            return
        recovered = False
        autosave = self._autosave_path(path)
        if interactive and autosave.exists():
            try:
                newer = autosave.stat().st_mtime > path.stat().st_mtime
            except OSError:
                newer = False
            if newer:
                answer = QMessageBox.question(
                    self,
                    "Autosaved changes",
                    f"{path.name} has unsaved changes from an autosave.\n\n"
                    "Open the recovered version?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes,
                )
                if answer == QMessageBox.StandardButton.Yes:
                    try:
                        project = Project.open(autosave)
                    except Exception as exc:  # noqa: BLE001
                        QMessageBox.warning(
                            self,
                            "Autosave could not be read",
                            f"{exc}\n\nOpening the last saved project instead.",
                        )
                    else:
                        autosave.unlink(missing_ok=True)
                        self._set_project(project, path=path)
                        self._show_first_object()
                        self._remember_recent(path)
                        self._set_dirty(True)
                        self.statusBar().showMessage(
                            "Recovered autosaved changes; save to keep them", 8000
                        )
                        return
                else:
                    autosave.unlink(missing_ok=True)
        try:
            project = Project.open(path)
        except Exception as exc:
            if not interactive:
                raise
            backup = Project.backup_path(path)
            if not backup.exists():
                QMessageBox.critical(
                    self, "Open failed", f"Could not open project:\n{exc}"
                )
                return
            answer = QMessageBox.question(
                self,
                "Open failed",
                f"Could not open project:\n{exc}\n\n"
                f"The previous version was kept at:\n{backup}\n\nOpen that instead?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            try:
                project = Project.open(backup)
            except Exception as backup_exc:  # noqa: BLE001
                QMessageBox.critical(
                    self,
                    "Recovery failed",
                    f"Could not open the backup either:\n{backup_exc}",
                )
                return
            recovered = True
        self._set_project(project, path=path)
        self._show_first_object()
        self._remember_recent(path)
        if recovered:
            self._set_dirty(True)
            self.statusBar().showMessage(
                f"Recovered the previous save of {path.name}; save to keep it",
                8000,
            )
        else:
            self.statusBar().showMessage(f"Opened {path}", 4000)

    def _show_first_object(self) -> None:
        """Open the first graph (or worksheet) so the window is not blank.

        Opening a project used to leave the central area empty, which looks
        like the file failed to load.
        """
        if self.project.graphs:
            self._open_graph_tab(self.project.graphs[0])
            return
        for book in self.project.workbooks:
            if book.sheets:
                self._open_sheet_tab(book.sheets[0])
                return

    def _action_save(self) -> bool:
        if self._path is None:
            return self._action_save_as()
        try:
            self.project.save(self._path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Save failed", f"Could not save project:\n{exc}")
            return False
        # Remember what we just wrote: the save replaces the file, and the
        # watcher reports that as an outside change a moment later.
        self._own_write = self._file_stamp(self._path)
        self._set_dirty(False)
        self._autosave_path(self._path).unlink(missing_ok=True)
        self._schedule_autosave()
        self._remember_recent(self._path)
        self.statusBar().showMessage(f"Saved {self._path}", 4000)
        return True

    def _action_save_as(self) -> bool:
        default = str(self._path) if self._path else f"{self.project.name}.rsproj"
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Project As", default, PROJECT_FILTER
        )
        if not path:
            return False
        if not path.endswith(".rsproj"):
            path += ".rsproj"
        self._path = Path(path)
        return self._action_save()

    def _action_import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import Data", "", _DATA_FILTER)
        if not path:
            return
        from graphmatrix.ui.import_dialog import ImportOptionsDialog

        options = ImportOptionsDialog(path, self)
        if not options.exec():
            return
        self._import_paths([path], options=options.options())

    def _import_paths(self, paths, *, interactive: bool = True, options=None) -> None:
        """Import one or more data files, each as its own undoable step."""
        paths = [str(p) for p in paths]
        commands: list = []
        first_book = None
        failures: list[tuple[str, str]] = []
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self.statusBar().showMessage(f"Importing {len(paths)} file(s)…", 0)
        try:
            for path in paths:
                try:
                    kwargs = options if (options and len(paths) == 1) else {}
                    book = import_file(path, **kwargs)
                except Exception as exc:  # noqa: BLE001
                    failures.append((Path(path).name, str(exc)))
                    if interactive and len(paths) == 1:
                        QMessageBox.critical(
                            self, "Import failed", f"Could not import:\n{exc}"
                        )
                    continue
                book.name = self.project.unique_name(book.name)
                commands.append(AddWorkbookCommand(self.project, book))
                self.provenance.record_import(path, book.name)
                if first_book is None:
                    first_book = book
        finally:
            QApplication.restoreOverrideCursor()
        if failures:
            detail = "\n".join(f"{name}: {error}" for name, error in failures[:10])
            QMessageBox.warning(
                self,
                "Some files were not imported",
                detail + ("\n…" if len(failures) > 10 else ""),
            )
        if not commands:
            return
        if len(commands) == 1:
            self.commands.push(commands[0])
        else:
            self.commands.push(
                MacroCommand(commands, f"Import ({len(commands)} files)")
            )
        if first_book is not None and first_book.sheets and len(paths) == 1:
            self._open_sheet_tab(first_book.sheets[0])
        skipped = f" · {len(failures)} skipped" if failures else ""
        self.statusBar().showMessage(f"Imported {len(commands)} file(s){skipped}", 5000)

    def _action_batch_import(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Batch Import", "", _DATA_FILTER)
        if paths:
            self._import_paths(paths, interactive=False)

    def _action_live_data(self) -> None:
        from graphmatrix.ui.live_dialog import LiveDataDialog

        LiveDataDialog(self, controller=self.live, parent=self).show()

    def _action_batch_analysis(self) -> None:
        from graphmatrix.core.batch import run_recipe_over_files
        from graphmatrix.core.recipes import load_recipe

        recipe_path, _ = QFileDialog.getOpenFileName(
            self, "Open Analysis Recipe", "", "GraphMatrix Recipe (*.json *.rsr)"
        )
        if not recipe_path:
            return
        try:
            recipe = load_recipe(recipe_path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Recipe failed", str(exc))
            return
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Select Data Files", "", _DATA_FILTER
        )
        if not paths:
            return
        out_dir = QFileDialog.getExistingDirectory(
            self, "Report / Figure Output Folder"
        )
        items = run_recipe_over_files(
            paths, recipe, report_dir=out_dir or None, export_dir=out_dir or None
        )
        ok = sum(1 for item in items if item.ok)
        self.statusBar().showMessage(
            f"Batch analysis: {ok}/{len(items)} succeeded", 6000
        )
        failures = [item for item in items if not item.ok]
        if failures:
            QMessageBox.warning(
                self,
                "Batch failures",
                "\n".join(f"{item.path.name}: {item.error}" for item in failures[:10]),
            )

    # ------------------------------------------------------------ drag & drop
    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if not paths:
            return
        projects = [p for p in paths if p.lower().endswith(".rsproj")]
        data = [p for p in paths if not p.lower().endswith(".rsproj")]
        if projects:
            # Dropping a project replaces the open one, exactly like File → Open.
            if not self._confirm_discard():
                event.acceptProposedAction()
                return
            self._open_project_path(projects[0])
        if data:
            self._import_paths(data, interactive=False)
        event.acceptProposedAction()

    # ---------------------------------------------------------------- edit ops
    def _action_undo(self) -> None:
        self.commands.undo()

    def _action_redo(self) -> None:
        self.commands.redo()

    def _action_timeline(self) -> None:
        """Show and focus the branching undo timeline."""
        self.dock_timeline.show()
        self.dock_timeline.raise_()
        self.timeline_panel.refresh()
        self.timeline_panel.select_node(self.commands.current_id)
        self.statusBar().showMessage(
            "Timeline: select any step and Go to / Branch Here", 4000
        )

    # ------------------------------------------------------------------ rename
    def _action_rename(self) -> None:
        self._action_rename_for(self.project_panel.current_object())

    def _action_delete_selected(self) -> None:
        obj = self.project_panel.current_object()
        if obj is None or isinstance(obj, Project):
            self.statusBar().showMessage(
                "Select a graph, workbook, sheet or column to delete", 3000
            )
            return
        self._action_delete_object(obj)

    def _graphs_using(self, obj) -> list[str]:
        """Names of graphs whose plots read the data that ``obj`` holds."""
        if isinstance(obj, Column):
            sheet = self._sheet_for_column(obj)
            if sheet is None:
                return []
            source = sheet_label(self.project, sheet)
            column = obj.name
        elif isinstance(obj, Worksheet):
            source = sheet_label(self.project, obj)
            column = None
        elif isinstance(obj, Workbook):
            source = None
            column = None
        else:
            return []

        def touches(spec) -> bool:
            if column is None:
                if source is None:
                    return spec.source.startswith(f"{obj.name}/")
                return spec.source == source
            if spec.source != source:
                return False
            return column in {
                spec.x,
                spec.y,
                spec.yerr,
                spec.xerr,
                getattr(spec, "z", ""),
            }

        names = [
            graph.name
            for graph in self.project.graphs
            if any(touches(spec) for layer in graph.layers for spec in layer.plots)
        ]
        return names

    def _confirm_data_delete(self, obj) -> bool:
        """Ask before deleting data that a graph still reads."""
        users = self._graphs_using(obj)
        if not users:
            return True
        label = getattr(obj, "name", "this data")
        listed = ", ".join(users[:5]) + ("…" if len(users) > 5 else "")
        answer = QMessageBox.question(
            self,
            "Data in use",
            f"{label} is used by {len(users)} graph(s): {listed}.\n\n"
            "Delete it and leave those plots without data? "
            "Undo restores both the data and the plots.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _action_delete_object(self, obj) -> None:
        """Delete the selected object as one undoable step.

        Open tabs for the deleted graph/worksheet are closed first; Ctrl+Z
        restores the model object (tabs can be re-opened from the tree).
        Data that a graph reads is never removed without a confirmation.
        """
        if isinstance(obj, (Workbook, Worksheet, Column)) and not (
            self._confirm_data_delete(obj)
        ):
            return
        if isinstance(obj, Graph):
            # close any open tab
            view = self._views.get(id(obj))
            if view is not None:
                idx = self.tabs.indexOf(view)
                if idx >= 0:
                    self.tabs.removeTab(idx)
                del self._views[id(obj)]
                if self._active_graph_view is view:
                    self._active_graph_view = None
            self.commands.push(RemoveGraphCommand(self.project, obj))
        elif isinstance(obj, Workbook):
            self.commands.push(RemoveWorkbookCommand(self.project, obj))
        elif isinstance(obj, Worksheet):
            book = self._workbook_for(obj)
            if book is None:
                return
            view = self._views.get(id(obj))
            if view is not None:
                idx = self.tabs.indexOf(view)
                if idx >= 0:
                    self.tabs.removeTab(idx)
                del self._views[id(obj)]
            self.commands.push(RemoveWorksheetCommand(book, obj))
        elif isinstance(obj, Column):
            sheet = self._sheet_for_column(obj)
            if sheet is None:
                return
            self.commands.push(RemoveColumnCommand(sheet, obj))
        else:
            return
        self.project_panel.refresh()
        self.properties_panel.show_object(None)
        self._update_availability()

    # -- graph layout types --------------------------------------------------
    def _resolve_graph_type(self, text: str) -> str | None:
        """Map a value, full label, or short label to a graph-type value."""
        raw = (text or "").strip().lower()
        if not raw:
            return None
        for gtype in GRAPH_TYPES:
            label = GRAPH_TYPE_LABELS[gtype.value]
            short = label.split(" (")[0].lower()
            if raw in (gtype.value.lower(), label.lower(), short):
                return gtype.value
        return None

    def _sync_graph_type_actions(self, graph: Graph | None) -> None:
        """Mirror the active graph's type in the menu checks and toolbar button."""
        current = getattr(graph, "graph_type", "") if graph is not None else ""
        if hasattr(self, "_graph_type_actions"):
            self._graph_type_group.setExclusive(False)
            for value, action in self._graph_type_actions.items():
                action.blockSignals(True)
                action.setChecked(value == current)
                action.blockSignals(False)
            self._graph_type_group.setExclusive(True)
        button = getattr(self, "graph_type_button", None)
        if button is not None:
            name = _GRAPH_TYPE_ICONS.get(current)
            button.setIcon(ui_icon(name) if name else QIcon())
            button.setToolTip(
                f"Graph type: {graph_type_label(current)}"
                if current
                else "Graph type: no graph open"
            )

    def _action_set_graph_type(self, graph_type: str) -> None:
        """Apply a layout template to the active (or selected) graph."""
        view = self._active_graph_view
        if view is None:
            selected = self.project_panel.current_object()
            if isinstance(selected, Graph):
                self._open_graph_tab(selected)
                view = self._active_graph_view
        label = graph_type_label(graph_type)
        if view is None:
            self.statusBar().showMessage(f"Open a graph to switch it to {label}", 4000)
            self._sync_graph_type_actions(None)
            return
        view.set_graph_type(graph_type)
        self._sync_graph_type_actions(view.graph)
        if (
            getattr(view.graph, "graph_type", "")
            in (GraphType.STACK.value, GraphType.X_TWIN.value)
            and view.graph.num_layers < 2
        ):
            self.statusBar().showMessage(
                f"Graph type: {label} — add layers (Graph → Add Layer) to show panels",
                6000,
            )
        else:
            self.statusBar().showMessage(f"Graph type: {label}", 3000)

    def _apply_property(self, obj, key: str, text: str) -> None:
        """Apply a value edited in the Properties inspector."""
        if not isinstance(obj, Graph):
            return
        if key == "Graph type":
            value = self._resolve_graph_type(text)
            if value is None:
                QMessageBox.warning(
                    self,
                    "Unknown graph type",
                    f"\u201c{text}\u201d is not one of the graph layout types.",
                )
                self.properties_panel.show_object(obj)
                return
            if value != obj.graph_type:
                self.commands.push(SetGraphTypeCommand(obj, value))
                self.statusBar().showMessage(
                    f"Graph type: {graph_type_label(value)}", 3000
                )
            self.properties_panel.show_object(obj)
            return

        field, caster = _GRAPH_PROPERTY_CASTS.get(key, (None, None))
        if field is None:
            return
        try:
            value = caster(str(text).strip())
        except (TypeError, ValueError):
            QMessageBox.warning(
                self, "Invalid value", f"\u201c{text}\u201d is not a valid {key}."
            )
            self.properties_panel.show_object(obj)
            return
        if field in ("layout_rows", "layout_cols"):
            value = max(1, min(12, int(value)))
        elif field == "y_delta":
            value = max(-1e6, min(1e6, float(value)))
        elif field == "stack_offset":
            value = max(0.1, min(100.0, float(value)))
        else:
            value = max(0.0, min(100.0, float(value)))
        self.commands.push(SetAttributesCommand(obj, "Edit Layout", **{field: value}))
        self.properties_panel.show_object(obj)

    def _action_rename_for(self, obj) -> None:
        if obj is None:
            self.statusBar().showMessage(
                "Select a project, workbook, worksheet, or graph to rename", 3000
            )
            return
        old = getattr(obj, "name", "") or ""
        new_name, ok = QInputDialog.getText(self, "Rename", "Name:", text=old)
        if not ok:
            self.properties_panel.show_object(obj)
            return
        self._apply_rename(obj, new_name)

    def _apply_rename(self, obj, new_name: str | None = None) -> None:
        """Apply a rename (with validation and source-rewriting) as one undo step."""
        if obj is None:
            return
        if new_name is None:
            self._action_rename_for(obj)
            return
        old = getattr(obj, "name", "") or ""
        new_name = (new_name or "").strip()
        if not new_name or new_name == old:
            self._resync_after_rename(obj)
            return
        if not self._rename_available(obj, new_name):
            QMessageBox.warning(
                self, "Name in use", f"\u201c{new_name}\u201d is already used."
            )
            self._resync_after_rename(obj)
            return
        command = self._rename_command(obj, new_name)
        if command is None:
            self._resync_after_rename(obj)
            return
        self.commands.push(command)
        self._resync_after_rename(obj)
        self._sync_tab_titles()
        self.statusBar().showMessage(f"Renamed to \u201c{new_name}\u201d", 3000)

    def _rename_available(self, obj, name: str) -> bool:
        if isinstance(obj, Project):
            return True
        if isinstance(obj, Workbook):
            return all(b is obj or b.name != name for b in self.project.workbooks)
        if isinstance(obj, Worksheet):
            book = self._workbook_for(obj)
            return book is None or all(s is obj or s.name != name for s in book.sheets)
        if isinstance(obj, Graph):
            return all(g is obj or g.name != name for g in self.project.graphs)
        if isinstance(obj, Column):
            sheet = self._sheet_for_column(obj)
            return sheet is None or all(
                c is obj or c.name != name for c in sheet.columns
            )
        return True

    def _rename_command(self, obj, name: str):
        if isinstance(obj, Workbook):
            return RenameWorkbookCommand(self.project, obj, name)
        if isinstance(obj, Worksheet):
            book = self._workbook_for(obj)
            return (
                RenameWorksheetCommand(self.project, book, obj, name) if book else None
            )
        if isinstance(obj, Column):
            sheet = self._sheet_for_column(obj)
            if sheet is not None:
                return RenameColumnCommand(self.project, sheet, obj, name)
        if isinstance(obj, (Project, Graph)):
            return RenameCommand(obj, name)
        return None

    def _workbook_for(self, sheet: Worksheet) -> Workbook | None:
        for book in self.project.workbooks:
            if sheet in book.sheets:
                return book
        return None

    def _sheet_for_column(self, column: Column) -> Worksheet | None:
        for book in self.project.workbooks:
            for sheet in book.sheets:
                if column in sheet.columns:
                    return sheet
        return None

    def _resync_after_rename(self, obj) -> None:
        self.project_panel.set_project(self.project)
        self._update_title()
        self.properties_panel.show_object(obj)

    def _sync_tab_titles(self) -> None:
        for index in range(self.tabs.count()):
            widget = self.tabs.widget(index)
            if isinstance(widget, WorksheetView):
                self.tabs.setTabText(index, widget.sheet.name)
            elif isinstance(widget, GraphView):
                self.tabs.setTabText(index, widget.graph.name)

    def _action_set_theme(self, preset_id: str) -> None:
        app = QApplication.instance()
        if app is None:
            return
        applied = apply_theme(app, preset=preset_id)
        save_preset(applied)
        action = self._theme_actions.get(applied)
        if action is not None and not action.isChecked():
            action.setChecked(True)
        for view in self._views.values():
            if hasattr(view, "on_theme_changed"):
                view.on_theme_changed()
        label = next((p.label for p in presets() if p.id == applied), applied)
        self.statusBar().showMessage(f"{label} theme applied", 2500)

    def _on_stack_changed(self) -> None:
        undo = self.registry.action("edit.undo")
        redo = self.registry.action("edit.redo")
        undo.setEnabled(self.commands.can_undo)
        redo.setEnabled(self.commands.can_redo)
        undo.setText("Undo")
        redo.setText("Redo")
        undo.setToolTip(f"Undo {self.commands.undo_label}".strip())
        redo.setToolTip(f"Redo {self.commands.redo_label}".strip())
        # Keep the shortcut in the tooltip: it says what will be undone *and*
        # how to undo it again.
        for action in (undo, redo):
            shortcut = action.shortcut().toString(
                QKeySequence.SequenceFormat.NativeText
            )
            if shortcut:
                action.setToolTip(f"{action.toolTip()} ({shortcut})")
        last = self.commands.last_command
        if (
            self.commands.last_change == "push"
            and isinstance(last, SetCellValueCommand)
            and self.project is not None
        ):
            self._refresh_after_cell_edit(last)
            self._update_status_info()
            self._update_availability()
            self._set_dirty(True)
            return
        if self.project is not None:
            self.project_panel.refresh()
            self._refresh_open_views()
            self._sync_journal_actions(self._active_graph())
            self._sync_graph_type_actions(
                self._active_graph_view.graph if self._active_graph_view else None
            )
            selected = self.project_panel.current_object()
            if isinstance(selected, Graph):
                self.properties_panel.show_object(selected)
        self._update_status_info()
        self._update_availability()
        self._set_dirty(True)

    def _refresh_after_cell_edit(self, command: SetCellValueCommand) -> None:
        """Update just the edited cell and the graphs that read its sheet.

        Rebuilding every open worksheet and graph after each keystroke was the
        dominant cost on large sheets (and it threw away the cursor).
        """
        source = sheet_label(self.project, command.sheet)
        for view in self._views.values():
            if isinstance(view, WorksheetView) and view.sheet is command.sheet:
                view.update_cell(command.row, command.column_index)
            elif isinstance(view, GraphView):
                touches = any(
                    spec.source == source
                    for layer in view.graph.layers
                    for spec in layer.plots
                )
                if touches:
                    view.refresh()

    # ---------------------------------------------------------------- data ops
    def _action_add_workbook(self) -> None:
        book = Workbook(self.project.unique_name("Book"))
        book.add_sheet(Worksheet("Sheet1").populate_default_columns())
        self.commands.push(AddWorkbookCommand(self.project, book))

    def _action_add_worksheet(self) -> None:
        book = self._current_workbook()
        if book is None:
            self._action_add_workbook()
            book = self.project.workbooks[-1]
        self.commands.push(
            AddWorksheetCommand(
                book, Worksheet(book.next_sheet_name()).populate_default_columns()
            )
        )

    # -- worksheet row/column keyboard commands ------------------------------
    def _active_sheet_view(self) -> WorksheetView | None:
        widget = self.tabs.currentWidget()
        return widget if isinstance(widget, WorksheetView) else None

    def _on_active_sheet(self, message: str, callback) -> None:
        view = self._active_sheet_view()
        if view is None:
            self.statusBar().showMessage(f"Open a worksheet to {message}", 3000)
            return
        callback(view)

    def _action_add_row(self) -> None:
        self._on_active_sheet("add a row", lambda view: view.append_row())

    def _action_add_column(self) -> None:
        self._on_active_sheet("add a column", lambda view: view.append_column())

    def _action_insert_row_above(self) -> None:
        self._on_active_sheet("insert rows", lambda view: view.insert_rows_above())

    def _action_insert_row_below(self) -> None:
        self._on_active_sheet("insert rows", lambda view: view.insert_rows_below())

    def _action_delete_rows(self) -> None:
        self._on_active_sheet("delete rows", lambda view: view.delete_selected_rows())

    def _action_delete_columns(self) -> None:
        self._on_active_sheet(
            "delete columns", lambda view: view.delete_selected_columns()
        )

    def _on_tree_graph_type_requested(self, graph: Graph, graph_type: str) -> None:
        """Apply a layout type chosen from a graph's tree context menu."""
        view = self._views.get(id(graph))
        if view is None:
            self._open_graph_tab(graph)
        else:
            self.tabs.setCurrentWidget(view)
            self._active_graph_view = view
        self._action_set_graph_type(graph_type)

    def _on_tree_add_requested(self, kind: str, detail: str = "") -> None:
        """Create an object from the Project Explorer's “Add” submenu."""
        if kind == "workbook":
            self._action_add_workbook()
        elif kind == "worksheet":
            self._action_add_worksheet()
        elif kind == "graph":
            self._action_add_graph(detail or None)

    def _action_add_graph(self, graph_type: str | None = None) -> None:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self.statusBar().showMessage("Building graph…", 0)
        try:
            graph = make_default_graph(self.project, self.project.unique_name("Graph"))
            if graph_type is None:
                from graphmatrix.ui import preferences

                graph_type = str(preferences.get("graph/default_type", "simple"))
            if graph_type and graph_type != GraphType.SIMPLE.value:
                try:
                    gtype = GraphType(graph_type)
                except ValueError:
                    gtype = GraphType.SIMPLE
                graph.graph_type = gtype.value
                # A stack / x-twin template starts with two panels so the layout
                # is visible immediately; the second panel copies the first plot
                # spec (data references are shared, nothing is duplicated).
                if (
                    gtype in (GraphType.STACK, GraphType.X_TWIN, GraphType.STACK_LINE)
                    and graph.layers
                ):
                    source = graph.first_layer
                    if source.plots:
                        extra = Layer("Layer 2")
                        extra.plots = [copy.deepcopy(spec) for spec in source.plots]
                        graph.layers.append(extra)
                if gtype == GraphType.STACK_LINE:
                    for layer in graph.layers:
                        layer.y_mode = "normalized"
                graph.sync_layout()
            self.commands.push(AddGraphCommand(self.project, graph))
            self._open_graph_tab(graph)
            self._sync_graph_type_actions(
                self._active_graph_view.graph if self._active_graph_view else None
            )
        finally:
            QApplication.restoreOverrideCursor()
            self.statusBar().clearMessage()

    def _action_add_plot(self) -> None:
        if self._active_graph_view is None:
            QMessageBox.information(self, "No graph", "Open or create a graph first.")
            return
        self._active_graph_view.add_plot()

    def _plot_column(self, source: str, column_name: str) -> None:
        """Plot one column against its partner X/Y (worksheet context menu)."""
        if make_plot_for_column(self.project, source, column_name) is None:
            QMessageBox.information(
                self,
                "Cannot plot",
                f"\u201c{column_name}\u201d needs a matching X and Y column to plot against.",
            )
            return
        view = self._active_graph_view
        if view is None:
            graph = Graph(self.project.unique_name("Graph"))
            self.commands.push(AddGraphCommand(self.project, graph))
            self._open_graph_tab(graph)
            view = self._active_graph_view
        if view is None:
            return
        view.add_column_plot(source, column_name)
        self.statusBar().showMessage(f"Plotted \u201c{column_name}\u201d", 3000)

    def _action_add_layer(self) -> None:
        if self._active_graph_view is not None:
            self._active_graph_view.add_layer()

    def _action_add_annotation(self) -> None:
        if self._active_graph_view is None:
            QMessageBox.information(self, "No graph", "Open or create a graph first.")
            return
        self._active_graph_view.add_annotation()

    def _action_add_reference_line(self) -> None:
        if self._active_graph_view is None:
            QMessageBox.information(self, "No graph", "Open or create a graph first.")
            return
        self._active_graph_view.add_reference_line()

    def _action_toggle_hover(self) -> None:
        action = self.registry.action("graph.hover")
        if self._active_graph_view is None:
            action.setChecked(False)
            QMessageBox.information(self, "No graph", "Open or create a graph first.")
            return
        self._active_graph_view.set_hover(action.isChecked())

    def _add_annotation_to_active_graph(self, text: str) -> None:
        graph = self._active_graph()
        if graph is None:
            QMessageBox.information(
                self, "No graph", "Create or open a graph tab first."
            )
            return
        x, y = next_annotation_position(graph)
        self.commands.push(AddAnnotationCommand(graph, Annotation(text=text, x=x, y=y)))
        if self._active_graph_view is not None:
            self._active_graph_view.refresh()

    def _action_save_template(self) -> None:
        graph = self._active_graph()
        if graph is None:
            QMessageBox.information(self, "No graph", "Open a graph first.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Style Template",
            f"{graph.name}.rstpl",
            "GraphMatrix Template (*.rstpl *.json)",
        )
        if not path:
            return
        save_template(graph, path)
        self.statusBar().showMessage(f"Saved template {path}", 4000)

    def _action_apply_template(self) -> None:
        graph = self._active_graph()
        if graph is None:
            QMessageBox.information(self, "No graph", "Open a graph first.")
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Apply Style Template", "", "GraphMatrix Template (*.rstpl *.json)"
        )
        if not path:
            return
        try:
            template = load_template(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Template failed", str(exc))
            return
        apply_template(graph, template)
        if self._active_graph_view is not None:
            self._active_graph_view.refresh()
        self._mark_dirty()
        self.statusBar().showMessage(f"Applied template {path}", 4000)

    def _action_apply_journal(self, name: str) -> None:
        graph = self._active_graph()
        if graph is None:
            QMessageBox.information(self, "No graph", "Open a graph first.")
            return
        if name not in journal_names():
            QMessageBox.warning(
                self,
                "Unknown preset",
                f"Unknown journal preset {name!r}. Known: {', '.join(journal_names())}",
            )
            return
        self.commands.push(ApplyJournalPresetCommand(graph, name))
        if self._active_graph_view is not None:
            self._active_graph_view.refresh()
        self._mark_dirty()
        self.statusBar().showMessage(f"Applied journal preset: {name}", 4000)

    def _action_sample_data(self) -> None:
        sheet = self._current_sheet()
        if sheet is None:
            QMessageBox.information(
                self, "No worksheet", "Create a workbook and worksheet first."
            )
            return
        source = sheet_label(self.project, sheet)
        x = np.linspace(0.0, 2.0 * np.pi, 200)
        commands = []
        # A freshly created sheet starts with blank default X/Y columns;
        # sample data replaces them instead of sitting beside them.
        if [c.name for c in sheet.columns] == ["X", "Y"] and all(
            len(c) == 0 or np.isnan(c.float_data()).all() for c in sheet.columns
        ):
            commands.extend(RemoveColumnCommand(sheet, c) for c in sheet.columns)
        commands.extend(
            [
                AddColumnCommand(
                    sheet,
                    Column(
                        sheet.next_column_name(ColumnType.X),
                        ColumnType.X,
                        x,
                        units="rad",
                    ),
                    source=source,
                ),
                AddColumnCommand(
                    sheet,
                    Column(
                        sheet.next_column_name(ColumnType.Y),
                        ColumnType.Y,
                        np.sin(x),
                        comment="sin(x)",
                    ),
                    source=source,
                ),
            ]
        )
        self.commands.push(MacroCommand(commands, label="Add Sample Data"))
        self._open_sheet_tab(sheet)

    # ------------------------------------------------------------- analyze ops
    def _analysis_ready(self) -> bool:
        if self.project.workbooks:
            return True
        QMessageBox.information(
            self,
            "No data",
            "Import a data file or use Data → Add Sample Data first.",
        )
        return False

    def _run_dialog(self, dialog) -> None:
        if dialog.exec():
            try:
                result = dialog.run()
            except ValueError as exc:
                QMessageBox.warning(self, "Analysis needs a value", str(exc))
                return
            except Exception as exc:
                log.exception("analysis dialog %r failed", type(dialog).__name__)
                QMessageBox.critical(
                    self,
                    "Analysis failed",
                    f"{type(exc).__name__}: {exc}",
                )
                return
            sheet = dialog.sheet()
            source = sheet_label(self.project, sheet) if sheet is not None else ""
            self.provenance.record_analysis(result, source=source)
            AnalysisResultDialog(
                result,
                project=self.project,
                commands=self.commands,
                default_sheet=dialog.sheet(),
                add_to_graph=self._add_curve_to_active_graph,
                add_annotation=self._add_annotation_to_active_graph,
                parent=self,
            ).exec()

    def _analysis_preferences(self) -> dict:
        """Initial sheet/series for an analysis dialog.

        Prefer the active graph's selected (or first) plot and its X/Y, then
        the current worksheet if it holds data; otherwise the dialog falls
        back to the first sheet with real data, skipping blank defaults.
        """
        view = self._active_graph_view
        if isinstance(view, GraphView):
            spec = view._selected_spec()
            if spec is None:
                for layer in view.graph.layers:
                    if layer.plots:
                        spec = layer.plots[0]
                        break
            if spec is not None:
                sheet = self.project.sheet(spec.source)
                if sheet is not None:
                    return {
                        "preferred_sheet": sheet,
                        "preferred_x": spec.x,
                        "preferred_y": spec.y,
                        "preferred_yerr": spec.yerr or "",
                    }
        current = self._current_sheet()
        return {
            "preferred_sheet": current if sheet_has_data(current) else None,
            "preferred_x": "",
            "preferred_y": "",
            "preferred_yerr": "",
        }

    def _action_descriptive(self) -> None:
        if self._analysis_ready():
            self._run_dialog(
                DescriptiveDialog(self.project, self, **self._analysis_preferences())
            )

    def _action_regression(self) -> None:
        if self._analysis_ready():
            self._run_dialog(
                RegressionDialog(self.project, self, **self._analysis_preferences())
            )

    def _action_fit(self) -> None:
        if self._analysis_ready():
            self._run_dialog(
                FitDialog(self.project, self, **self._analysis_preferences())
            )

    def _action_peaks(self) -> None:
        if self._analysis_ready():
            self._run_dialog(
                PeaksDialog(self.project, self, **self._analysis_preferences())
            )

    def _action_deconvolution(self) -> None:
        if self._analysis_ready():
            self._run_dialog(
                DeconvolutionDialog(self.project, self, **self._analysis_preferences())
            )

    def _action_signal(self) -> None:
        if self._analysis_ready():
            self._run_dialog(
                SignalDialog(self.project, self, **self._analysis_preferences())
            )

    def _action_smooth(self) -> None:
        if self._analysis_ready():
            self._run_dialog(
                SignalDialog(
                    self.project,
                    self,
                    initial_operation="Smooth (Savitzky-Golay)",
                    **self._analysis_preferences(),
                )
            )

    def _action_slope(self) -> None:
        if self._analysis_ready():
            self._run_dialog(
                SlopeDialog(self.project, self, **self._analysis_preferences())
            )

    def _action_statistics(self) -> None:
        if self._analysis_ready():
            self._run_dialog(
                StatisticsDialog(self.project, self, **self._analysis_preferences())
            )

    def _action_batch_stats(self) -> None:
        result = batch_summary(self.project)
        self.provenance.record_analysis(result, source="")
        AnalysisResultDialog(result, parent=self).exec()

    def _action_digitize(self) -> None:
        dialog = DigitizeDialog(self)
        if not dialog.exec():
            return
        try:
            result = dialog.run()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(
                self, "Digitizing failed", f"{type(exc).__name__}: {exc}"
            )
            return
        sheet = self._current_sheet()
        source = sheet_label(self.project, sheet) if sheet is not None else ""
        self.provenance.record_analysis(result, source=source)
        AnalysisResultDialog(
            result,
            project=self.project,
            commands=self.commands,
            default_sheet=sheet,
            add_to_graph=self._add_curve_to_active_graph,
            add_annotation=self._add_annotation_to_active_graph,
            parent=self,
        ).exec()

    def _add_curve_to_active_graph(self, sheet, name, x, y) -> None:
        graph = self._active_graph()
        if graph is None or sheet is None:
            QMessageBox.information(
                self, "No graph", "Create or open a graph tab first."
            )
            return
        source = sheet_label(self.project, sheet)
        xname = sheet.unique_column_name(f"{name}_X")
        yname = sheet.unique_column_name(f"{name}_Y")
        self.commands.push(
            MacroCommand(
                [
                    AddColumnCommand(
                        sheet, Column(xname, ColumnType.X, x), source=source
                    ),
                    AddColumnCommand(
                        sheet, Column(yname, ColumnType.Y, y), source=source
                    ),
                    AddPlotCommand(
                        graph,
                        graph.first_layer,
                        PlotSpec(source=source, x=xname, y=yname, legend=name),
                    ),
                ],
                label=f"Plot {name}",
            )
        )
        if self._active_graph_view is not None:
            self._active_graph_view.refresh()

    # -------------------------------------------------------------- export ops
    def _action_export_graph(self) -> None:
        graph = self._active_graph()
        if graph is None:
            QMessageBox.information(self, "No graph", "Open a graph first.")
            return
        # The options come first: the format chosen here decides the file
        # name and the filter of the save dialog.
        options = ExportGraphDialog(self, graph)
        if not options.exec():
            return
        fmt = options.format.currentData() or "pdf"
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Graph As",
            f"{graph.name}.{fmt}",
            _EXPORT_FILTERS.get(fmt, GRAPH_FILTER),
        )
        if not path:
            return
        path = _normalized_export_path(path, default=fmt)
        aspect, scale = self._export_geometry(options)
        try:
            export_graph(
                graph,
                self.project,
                path,
                width_mm=options.width.value(),
                height_mm=options.height.value(),
                dpi=options.dpi.value(),
                transparent=options.transparent.isChecked(),
                theme=current_preset(),
                aspect=aspect,
                scale=scale,
                white_background=options.white_background.isChecked(),
                view_limits=self._view_limits_for(graph),
                show_grid=options.grid.isChecked(),
            )
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            QMessageBox.critical(self, "Export failed", f"{type(exc).__name__}: {exc}")
            return
        self.statusBar().showMessage(f"Exported {path}", 4000)

    def _view_limits_for(self, graph: Graph) -> dict:
        """The limits of the graph's view on screen, per layer.

        Exporting what is on screen (a zoomed or panned figure included) is
        what keeps the "what you see is what you get" rule.
        """
        view = self._views.get(id(graph))
        if isinstance(view, GraphView):
            return view.current_limits()
        return {}

    def _action_export_all_graphs(self) -> None:
        if not self.project.graphs:
            QMessageBox.information(self, "No graphs", "This project has no graphs.")
            return
        options = ExportGraphDialog(self)
        if not options.exec():
            return
        fmt = options.format.currentData() or "pdf"
        directory = QFileDialog.getExistingDirectory(
            self, "Export All Graphs To Folder"
        )
        if not directory:
            return
        out_dir = Path(directory)
        targets = [out_dir / f"{graph.name}.{fmt}" for graph in self.project.graphs]
        existing = [target for target in targets if target.exists()]
        if existing and (
            QMessageBox.question(
                self,
                "Overwrite files?",
                f"{len(existing)} file(s) already exist in this folder.\n\n"
                "Overwrite them?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        exported = 0
        failures: list[tuple[str, str]] = []
        aspect, scale = self._export_geometry(options)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            for graph, target in zip(self.project.graphs, targets, strict=False):
                try:
                    export_graph(
                        graph,
                        self.project,
                        target,
                        width_mm=options.width.value(),
                        height_mm=options.height.value(),
                        dpi=options.dpi.value(),
                        transparent=options.transparent.isChecked(),
                        theme=current_preset(),
                        aspect=aspect,
                        scale=scale,
                        white_background=options.white_background.isChecked(),
                        view_limits=self._view_limits_for(graph),
                        show_grid=options.grid.isChecked(),
                    )
                    exported += 1
                except Exception as exc:  # noqa: BLE001
                    failures.append((graph.name, str(exc)))
        finally:
            QApplication.restoreOverrideCursor()
        if failures:
            detail = "\n".join(f"{name}: {error}" for name, error in failures[:10])
            QMessageBox.warning(
                self,
                "Some graphs were not exported",
                f"{exported} exported, {len(failures)} failed.\n\n{detail}",
            )
        self.statusBar().showMessage(
            f"Exported {exported} graph(s) as {fmt.upper()} to {out_dir}", 5000
        )

    def _export_geometry(self, options) -> tuple[float | None, float]:
        """Aspect ratio and typography scale for an export.

        With "Match on-screen proportions" the file keeps the shape of the
        figure on screen and its typography, line widths and markers are
        scaled by the page/canvas ratio — that is what makes the export look
        like the preview instead of a differently sized page.
        """
        if not options.match_screen.isChecked():
            return None, 1.0
        view = self._active_graph_view
        if view is None or not hasattr(view, "canvas"):
            return None, 1.0
        try:
            widget = self._export_surface(view)
            figure = getattr(view.canvas, "_fig", None)
            toolbar = getattr(view.canvas, "_toolbar", None)
            width = widget.width()
            height = widget.height()
            if toolbar is not None:
                height -= toolbar.height()
            dpi = float(getattr(figure, "dpi", 0) or 0) or float(
                widget.logicalDpiX() or 96
            )
        except Exception:  # noqa: BLE001 - the view may be closing
            return None, 1.0
        if width <= 0 or height <= 0:
            return None, 1.0
        screen_w, screen_h = width / dpi, height / dpi
        aspect = screen_w / screen_h
        options.height.setValue(round(options.width.value() / aspect, 2))
        scale = (options.width.value() / 25.4) / screen_w
        return aspect, max(0.05, min(4.0, scale))

    def _export_surface(self, view) -> object:
        """The widget that shows the figure (the exportable surface).

        The matplotlib canvas draws its figure on an "artboard" inside a
        workspace; the artboard is what the file shows, so its size decides
        the proportions of the export.
        """
        canvas = view.canvas
        surface = getattr(canvas, "artboard", None)
        if callable(surface):
            try:
                return surface()
            except Exception:
                log.debug("ignored exception", exc_info=True)
        return canvas.widget()

    def _save_text(self, path: str, text: str, what: str) -> bool:
        """Write a text file, reporting a readable error instead of raising."""
        try:
            Path(path).write_text(text, encoding="utf-8")
        except OSError as exc:
            QMessageBox.critical(
                self,
                f"{what} failed",
                f"Could not write:\n{path}\n\n{exc}",
            )
            return False
        return True

    def _action_export_sheet(self) -> None:
        sheet = self._current_sheet()
        if sheet is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Worksheet as CSV", f"{sheet.name}.csv", "CSV (*.csv)"
        )
        if not path:
            return
        try:
            export_delimited(sheet, path)
        except Exception as exc:
            log.exception("worksheet export failed")
            QMessageBox.critical(
                self, "Export failed", f"Could not write:\n{path}\n\n{exc}"
            )
            return
        self.statusBar().showMessage(f"Exported {path}", 4000)

    def _action_export_script(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Project as Python Script",
            f"{self.project.name}.py",
            "Python (*.py)",
        )
        if not path:
            return
        try:
            script = project_to_script(self.project)
        except Exception as exc:
            log.exception("script generation failed")
            QMessageBox.critical(
                self, "Export failed", f"Could not build the script:\n{exc}"
            )
            return
        if self._save_text(path, script, "Export script"):
            self.statusBar().showMessage(f"Exported script {path}", 4000)

    def _action_export_bundle(self) -> None:
        directory = QFileDialog.getExistingDirectory(
            self, "Export Analysis Bundle To Folder"
        )
        if not directory:
            return
        try:
            bundle = export_analysis_bundle(self.project, self.provenance, directory)
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            QMessageBox.critical(self, "Bundle failed", f"{type(exc).__name__}: {exc}")
            return
        counts = ", ".join(f"{len(v)} {k}" for k, v in bundle.files.items() if v)
        QMessageBox.information(
            self,
            "Analysis bundle",
            f"Wrote a reproducible bundle to:\n{bundle.root}\n\n{counts}",
        )
        self.statusBar().showMessage(f"Exported bundle to {bundle.root}", 6000)

    # --------------------------------------------------------------- tool ops
    def _toggle_console(self, *_args) -> None:
        self.dock_console.setVisible(self.registry.action("tools.console").isChecked())

    def _toggle_record(self, *_args) -> None:
        action = self.registry.action("tools.record")
        if action.isChecked():
            self.recorder.start()
            self.statusBar().showMessage("Recording macro…")
        else:
            self.recorder.stop()
            self.statusBar().showMessage(
                f"Stopped recording ({self.recorder.count} steps)", 4000
            )

    def _action_save_macro(self) -> None:
        if self.recorder.count == 0:
            QMessageBox.information(
                self,
                "Nothing recorded",
                "Enable Record Macro, make some edits, then save.",
            )
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Macro", "macro.py", "Python (*.py)"
        )
        if not path:
            return
        try:
            script = self.recorder.script()
        except Exception as exc:
            log.exception("macro generation failed")
            QMessageBox.critical(self, "Save macro failed", str(exc))
            return
        if self._save_text(path, script, "Save macro"):
            self.statusBar().showMessage(f"Saved macro {path}", 4000)

    def _action_run_macro(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Run Script", "", "Python (*.py)")
        if not path:
            return
        answer = QMessageBox.question(
            self,
            "Run script",
            f"Run {Path(path).name}?\n\nIt runs Python against this project and "
            "can change or delete your data.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            source = Path(path).read_text(encoding="utf-8")
        except OSError as exc:
            QMessageBox.critical(
                self, "Run script", f"Could not read:\n{path}\n\n{exc}"
            )
            return
        self.console.set_project(self.project)
        self.dock_console.show()
        self.registry.action("tools.console").setChecked(True)
        self.console.run_script(source)
        self.console.set_project(self.project)

    def _action_command_palette(self) -> None:
        palette = CommandPalette(self.registry, self)
        if palette.exec() and palette.selected_action:
            action = self.registry.action(palette.selected_action)
            if action.isEnabled():
                action.trigger()

    def _action_show_methods(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Analysis Methods")
        dialog.resize(640, 560)
        layout = QVBoxLayout(dialog)
        view = QPlainTextEdit(self.provenance.methods_markdown(self.project))
        view.setReadOnly(True)
        view.setFont(QFont("monospace"))
        layout.addWidget(view)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        buttons.accepted.connect(dialog.accept)
        layout.addWidget(buttons)
        dialog.exec()

    def _action_user_guide(self) -> None:
        guide = Path(__file__).resolve().parents[3] / "docs" / "USAGE.md"
        if guide.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(guide)))
        else:
            QDesktopServices.openUrl(
                QUrl(
                    "https://github.com/hitaishi2222/GraphMatrix/blob/main/docs/USAGE.md"
                )
            )

    def _action_open_log(self) -> None:
        from graphmatrix.log import log_path

        folder = log_path().parent
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _action_about(self) -> None:
        import PySide6

        from graphmatrix import __version__
        from graphmatrix.log import log_path

        QMessageBox.about(
            self,
            "About GraphMatrix",
            f"<b>GraphMatrix</b> {__version__}<br>"
            "A cross-platform scientific data analysis and graphing GUI.<br><br>"
            f"Python {sys.version.split()[0]} · Qt {qVersion()} · "
            f"PySide6 {PySide6.__version__}<br>"
            f"Log: {log_path()}<br><br>"
            '<a href="https://github.com/hitaishi2222/GraphMatrix">'
            "github.com/hitaishi2222/GraphMatrix</a>",
        )

    def _action_next_tab(self, step: int = 1) -> None:
        """Cycle through the open tabs (Ctrl+Tab / Ctrl+Shift+Tab)."""
        count = self.tabs.count()
        if count < 2:
            return
        self.tabs.setCurrentIndex((self.tabs.currentIndex() + step) % count)

    def _action_close_tab(self) -> None:
        """Close the tab in front of the user (Ctrl+W)."""
        index = self.tabs.currentIndex()
        if index < 0:
            return
        self._on_tab_closed(index)

    # -- canvas zoom ---------------------------------------------------------
    def _zoom_target(self):
        """The canvas the zoom actions work on, or None."""
        view = self._active_graph_view
        if view is None:
            return None
        canvas = getattr(view, "canvas", None)
        return canvas

    def _action_zoom_in(self) -> None:
        canvas = self._zoom_target()
        if canvas is not None:
            canvas.zoom_in()

    def _action_zoom_out(self) -> None:
        canvas = self._zoom_target()
        if canvas is not None:
            canvas.zoom_out()

    def _action_zoom_fit(self) -> None:
        canvas = self._zoom_target()
        if canvas is not None:
            canvas.fit()

    def _action_preferences(self) -> None:
        from graphmatrix.ui.preferences import PreferencesDialog

        dialog = PreferencesDialog(self)
        if dialog.exec():
            self._schedule_autosave()
            self.statusBar().showMessage("Preferences saved", 4000)

    def _action_shortcuts(self) -> None:
        from graphmatrix.ui.shortcuts_dialog import ShortcutsDialog

        dialog = ShortcutsDialog(self.registry, self)
        dialog.exec()

    # ---------------------------------------------------------------- helpers
    def _refresh_recent(self) -> None:
        """Re-read the recent list into the welcome page and the File menu."""
        paths = recent.prune(recent.load())
        recent.save(paths)
        entries = [(recent.display_name(path), path) for path in paths]
        self._welcome.set_recent(entries)
        self._recent_menu.clear()
        for label, path in entries:
            action = self._recent_menu.addAction(label)
            action.setToolTip(path)
            action.triggered.connect(
                lambda _checked=False, target=path: self._open_recent(target)
            )
        if not entries:
            empty = self._recent_menu.addAction("No recent projects")
            empty.setEnabled(False)
        self._recent_menu.setEnabled(bool(entries))

    def _remember_recent(self, path) -> None:
        recent.save(recent.remember(recent.load(), path))
        self._refresh_recent()

    def _open_recent(self, path: str) -> None:
        if not self._confirm_discard():
            return
        self._open_project_path(path)

    def _update_status_info(self) -> None:
        """What is open, on the right of the status bar (quiet, always there)."""
        view = self.tabs.currentWidget()
        if isinstance(view, WorksheetView):
            sheet = view.sheet
            text = (
                f"{view.source} · {sheet.num_rows} rows × {sheet.num_columns} columns"
            )
        elif isinstance(view, GraphView):
            plots = sum(len(layer.plots) for layer in view.graph.layers)
            panels = view.graph.layout_rows * view.graph.layout_cols
            text = f"{view.graph.name} · {panels} panel(s) · {plots} plot(s)"
        else:
            text = ""
        self._status_info.setText(text)

    def _set_available(self, action_id: str, ok: bool, reason: str = "") -> None:
        """Enable an action, and say why in its tooltip when it cannot run."""
        try:
            action = self.registry.action(action_id)
        except KeyError:
            return
        action.setEnabled(ok)
        tips = getattr(self, "_action_tips", {})
        base = tips.get(action_id, action.text())
        if ok:
            action.setToolTip(base)
        elif reason:
            action.setToolTip(f"{base} — {reason}")

    def _update_availability(self) -> None:
        """Keep actions in step with what is open and selected.

        This is what makes a menu item grey instead of opening a "No graph"
        dialog, and the tooltip says what is missing.
        """
        if not hasattr(self, "_action_tips"):
            return
        sheet = self._current_sheet()
        active_graph = isinstance(self.tabs.currentWidget(), GraphView)
        selected = self.project_panel.current_object()
        # Fresh sheets ship blank default X/Y columns, so column count is not
        # data: an analysis menu must stay grey until a cell holds a value.
        has_data = any(
            column.has_values
            for book in self.project.workbooks
            for s in book.sheets
            for column in s.columns
        )

        for action_id in (
            "analyze.descriptive",
            "analyze.regression",
            "analyze.fit",
            "analyze.slope",
            "analyze.peaks",
            "analyze.deconvolution",
            "analyze.signal",
            "analyze.smooth",
            "analyze.statistics",
            "analyze.batch_stats",
        ):
            self._set_available(action_id, has_data, "import data first")

        for action_id in (
            "graph.add_plot",
            "graph.add_layer",
            "graph.add_annotation",
            "graph.add_reference_line",
            "graph.hover",
            "graph.zoom_in",
            "graph.zoom_out",
            "graph.zoom_fit",
        ):
            self._set_available(action_id, active_graph, "open a graph first")
        self._set_available(
            "graph.add_plot",
            active_graph and has_data,
            "open a graph with data first",
        )
        for value, action in getattr(self, "_graph_type_actions", {}).items():
            action.setEnabled(active_graph)
            base = f"Lay the graph out as {GRAPH_TYPE_LABELS.get(value, value)}"
            action.setToolTip(base if active_graph else f"{base} — open a graph first")
        for action in getattr(self, "_journal_actions", {}).values():
            action.setEnabled(active_graph)

        self._set_available(
            "graph.new_from_data", has_data, "import data or add sample data first"
        )
        for action_id in ("graph.export", "export.graph"):
            self._set_available(
                action_id, self._active_graph() is not None, "open a graph first"
            )
        self._set_available(
            "export.all_graphs", bool(self.project.graphs), "this project has no graphs"
        )
        self._set_available(
            "export.sheet",
            sheet is not None and sheet.num_columns > 0,
            "open a worksheet with columns first",
        )
        for action_id in (
            "data.add_row",
            "data.add_column",
            "data.insert_row",
            "data.insert_row_below",
            "data.delete_rows",
            "data.delete_columns",
            "data.rows_cols",
            "data.sample",
        ):
            self._set_available(action_id, sheet is not None, "open a worksheet first")
        self._set_available(
            "edit.delete",
            selected is not None and not isinstance(selected, Project),
            "select a graph, workbook, sheet or column first",
        )

    def _current_workbook(self) -> Workbook | None:
        sel = self.project_panel.current_object()
        if isinstance(sel, Workbook):
            return sel
        if isinstance(sel, Column):
            sel = self._sheet_for_column(sel)
        if isinstance(sel, Worksheet):
            for book in self.project.workbooks:
                if sel in book.sheets:
                    return book
        return self.project.workbooks[0] if self.project.workbooks else None

    def _current_sheet(self) -> Worksheet | None:
        view = self.tabs.currentWidget()
        if isinstance(view, WorksheetView):
            return view.sheet
        sel = self.project_panel.current_object()
        if isinstance(sel, Column):
            sel = self._sheet_for_column(sel)
        if isinstance(sel, Worksheet):
            return sel
        book = self._current_workbook()
        return book.sheets[0] if book and book.sheets else None

    def _active_graph(self) -> Graph | None:
        if self._active_graph_view is not None:
            return self._active_graph_view.graph
        return self.project.graphs[0] if self.project.graphs else None

    # ------------------------------------------------------------------- tabs
    def _clear_panel_layouts(self) -> None:
        """Detach the side panels without ever leaving a visible top-level widget."""
        for layout in (self.axes_layout, self._plot_host_layout):
            while layout.count():
                item = layout.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    # Hide *before* detaching: setParent(None) on a visible
                    # child promotes it to a visible orphan window on desktop.
                    widget.hide()
                    widget.setParent(None)

    def _dispose_graph_view(self, view: QWidget) -> None:
        """Release the side panels of a graph tab that is being closed."""
        if not isinstance(view, GraphView):
            return
        for panel in (view.plot_panel, view.group_axis):
            if panel is None:
                continue
            self._plot_host_layout.removeWidget(panel)
            self.axes_layout.removeWidget(panel)
            panel.hide()
            panel.setParent(None)
            panel.deleteLater()

    def _on_tab_changed(self, index: int) -> None:
        widget = self.tabs.widget(index)
        self._update_status_info()
        # Swap the graph side panels (Plot + Axes) to the active graph view.
        self._clear_panel_layouts()
        self._plot_host_layout.addWidget(self._plot_placeholder)
        self.axes_layout.addWidget(self._axes_placeholder)
        if isinstance(widget, GraphView):
            self._plot_host_layout.addWidget(widget.plot_panel)
            self.axes_layout.addWidget(widget.group_axis)
            widget.plot_panel.show()
            widget.group_axis.show()
            self._plot_placeholder.hide()
            self._axes_placeholder.hide()
        else:
            self._plot_placeholder.show()
            self._axes_placeholder.show()
        if isinstance(widget, GraphView):
            self._active_graph_view = widget
            # Keep the tree (and with it the Properties panel) on the graph
            # that is open, so everything talks about the same object.
            self.project_panel.select_object(widget.graph)
            self.properties_panel.show_object(widget.graph)
            action = self.registry.action("graph.hover")
            action.blockSignals(True)
            action.setChecked(widget.hover_enabled)
            action.blockSignals(False)
            self._sync_journal_actions(widget.graph)
            self._sync_graph_type_actions(widget.graph)
        else:
            # Keep a reference to the last graph so "Plot column" from a
            # worksheet can target it, but the editor itself shows the
            # placeholders while a non-graph tab is in front.
            self._sync_graph_type_actions(None)
        self._update_availability()

    def _sync_journal_actions(self, graph: Graph | None) -> None:
        current = getattr(graph, "journal_preset", "") if graph is not None else ""
        for name, action in self._journal_actions.items():
            action.blockSignals(True)
            action.setChecked(name == current)
            action.blockSignals(False)

    def _on_graph_hover_changed(self, enabled: bool) -> None:
        action = self.registry.action("graph.hover")
        if action.isChecked() != enabled:
            action.blockSignals(True)
            action.setChecked(enabled)
            action.blockSignals(False)

    # -- linked brushing -----------------------------------------------------
    def _on_brush_requested(self, source: str, rows: list) -> None:
        """Graph clicks and sheet selections both funnel through the brush."""
        self.brush.set(source, rows)

    def _apply_brush(self, source: str, rows: list) -> None:
        """Broadcast the shared selection to every open sheet and graph tab."""
        for view in self._views.values():
            if isinstance(view, WorksheetView):
                view.set_row_highlight(rows if view.source == source else [])
            elif isinstance(view, GraphView):
                view.apply_brush(source, rows)

    def _on_tree_selection(self, obj) -> None:
        """Update the inspector for a selection; opening needs a double-click.

        Selecting with the arrow keys used to open a tab per graph, which
        flooded the workspace while browsing a project.
        """
        self._update_availability()

    def _on_object_activated(self, obj) -> None:
        if isinstance(obj, Worksheet):
            self._open_sheet_tab(obj)
        elif isinstance(obj, Graph):
            self._open_graph_tab(obj)
        elif isinstance(obj, Workbook) and obj.sheets:
            self._open_sheet_tab(obj.sheets[0])

    def _open_sheet_tab(self, sheet: Worksheet) -> None:
        view = self._views.get(id(sheet))
        if view is not None:
            self.tabs.setCurrentWidget(view)
            return
        self._hide_welcome()
        view = WorksheetView(
            sheet, self.commands, sheet_label(self.project, sheet), project=self.project
        )
        view.plot_column_requested.connect(
            lambda name, s=sheet: self._plot_column(sheet_label(self.project, s), name)
        )
        view.rows_selected.connect(self._on_brush_requested)
        view.message.connect(lambda text: self.statusBar().showMessage(text, 6000))
        self._views[id(sheet)] = view
        self.tabs.addTab(view, sheet.name)
        self._polish_tab_close_buttons()
        # If the brush already points at this sheet, tint it on arrival.
        view.set_row_highlight(self.brush.get(view.source))
        self.tabs.setCurrentWidget(view)

    def _open_graph_tab(self, graph: Graph) -> None:
        view = self._views.get(id(graph))
        self.dock_editor.show()
        if view is not None:
            self.tabs.setCurrentWidget(view)
            self._active_graph_view = view
            return
        self._hide_welcome()
        view = GraphView(graph, self.project, self.commands, on_change=self._mark_dirty)
        view.hover_changed.connect(self._on_graph_hover_changed)
        view.brush_requested.connect(self._on_brush_requested)
        view.import_requested.connect(self._action_import)
        self._views[id(graph)] = view
        self.tabs.addTab(view, graph.name)
        self._polish_tab_close_buttons()
        self.tabs.setCurrentWidget(view)
        self._active_graph_view = view
        self._sync_journal_actions(graph)

    def _refresh_open_views(self) -> None:
        for view in self._views.values():
            if isinstance(view, WorksheetView):
                view.populate()
            elif isinstance(view, GraphView):
                view.refresh()

    def _on_tab_closed(self, index: int) -> None:
        widget = self.tabs.widget(index)
        if isinstance(widget, GraphView):
            self._dispose_graph_view(widget)
        self.tabs.removeTab(index)
        for key, value in list(self._views.items()):
            if value is widget:
                del self._views[key]
                if value is self._active_graph_view:
                    self._active_graph_view = None
                break
        has_graph_tab = any(
            isinstance(self.tabs.widget(i), GraphView) for i in range(self.tabs.count())
        )
        if not has_graph_tab:
            self.dock_editor.hide()
        if self.tabs.count() == 0:
            self._clear_panel_layouts()
            self._plot_host_layout.addWidget(self._plot_placeholder)
            self.axes_layout.addWidget(self._axes_placeholder)
            self._plot_placeholder.show()
            self._axes_placeholder.show()
        self._update_availability()

    def _close_all_tabs(self) -> None:
        for view in list(self._views.values()):
            if isinstance(view, GraphView):
                self._dispose_graph_view(view)
        self._clear_panel_layouts()
        self.tabs.clear()
        self._views.clear()
        self._active_graph_view = None
        self._plot_host_layout.addWidget(self._plot_placeholder)
        self.axes_layout.addWidget(self._axes_placeholder)
        self._plot_placeholder.show()
        self._axes_placeholder.show()
        # An empty project gets the welcome page instead of a blank canvas.
        if not self.project.graphs and not any(
            book.sheets for book in self.project.workbooks
        ):
            self._show_welcome()

    # ---------------------------------------------------------------- plugins
    def _load_plugins(self) -> None:
        from graphmatrix.plugins.loader import PluginContext, load_plugins

        context = PluginContext(
            window=self,
            registry=self.registry,
            commands=self.commands,
            plugins_menu=self.plugins_menu,
        )
        self._plugins = load_plugins(context)
        failed = [p for p in self._plugins if not p.ok]
        if failed:
            self.statusBar().showMessage(
                "Plugin errors: " + ", ".join(f"{p.name} ({p.error})" for p in failed),
                10000,
            )

    # ------------------------------------------------------------- layout/state
    def _save_layout(self) -> None:
        from graphmatrix.ui.settings import app_settings

        settings = app_settings()
        if settings is None:
            return
        settings.setValue("window/geometry", self.saveGeometry())
        settings.setValue("window/state", self.saveState())
        settings.setValue(
            "window/tree_expanded", sorted(self.project_panel.expanded_paths())
        )
        settings.sync()

    def _restore_layout(self) -> None:
        from graphmatrix.ui.settings import app_settings

        settings = app_settings()
        if settings is None:
            return
        geometry = settings.value("window/geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        state = settings.value("window/state")
        if state is not None:
            self.restoreState(state)
        expanded = settings.value("window/tree_expanded")
        if expanded:
            if isinstance(expanded, str):
                expanded = [expanded]
            self.project_panel.set_expanded_paths(expanded)
        if not self.project.graphs:
            self.dock_editor.hide()

    def _action_reset_layout(self) -> None:
        self.resize(1440, 900)
        for dock in (
            self.dock_project,
            self.dock_properties,
            self.dock_console,
            self.dock_timeline,
        ):
            dock.setFloating(False)
        self.dock_project.show()
        self.dock_properties.show()
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.dock_project)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.dock_properties)
        self.dock_editor.setFloating(False)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock_editor)
        self.dock_editor.setVisible(bool(self.project.graphs))
        self.dock_console.hide()
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.dock_timeline)
        self.dock_timeline.hide()
        self.statusBar().showMessage("Layout reset", 3000)

    # ------------------------------------------------------------------ autosave
    @staticmethod
    def _autosave_path(path) -> Path:
        return Path(str(path) + ".autosave")

    def _schedule_autosave(self) -> None:
        from graphmatrix.ui import preferences

        minutes = int(preferences.get("general/autosave_minutes", 5))
        if not hasattr(self, "_autosave_timer"):
            return
        self._autosave_timer.stop()
        if minutes > 0:
            self._autosave_timer.start(minutes * 60_000)

    def _autosave(self) -> None:
        if not self._dirty or self._path is None:
            return
        try:
            self.project.save(self._autosave_path(self._path))
            log.debug("autosaved %s", self._path)
        except OSError:
            log.debug("autosave failed", exc_info=True)

    # ----------------------------------------------------------------- events
    def closeEvent(self, event) -> None:
        if not self.confirm_on_close or self._confirm_discard():
            self._save_layout()
            unregister_instance()
            event.accept()
        else:
            event.ignore()
