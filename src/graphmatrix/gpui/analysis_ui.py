"""Declarative GPUI panels and action dispatch for GraphMatrix analysis tools.

This module is the GPUI counterpart of :mod:`graphmatrix.ui.analysis_dialogs`:
it describes the analysis forms as plain, JSON-serializable specs, builds
``gpui_toolkit.ui`` nodes lazily, and routes ``analysis.run:<tool>`` actions to
the existing :mod:`graphmatrix.core.analysis` implementations. No numerical
work is duplicated here and ``gpui_toolkit`` is never imported at module import
time, so the specs and dispatch can be used (and tested) without the optional
GPUI extra.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs

from graphmatrix.core.analysis import (
    deconvolution,
    descriptive,
    fitting,
    peaks,
    ranged,
    regression,
    signal,
    statistics,
)
from graphmatrix.core.analysis.result import AnalysisResult
from graphmatrix.core.model import ColumnType, Project, Worksheet

#: Field kinds understood by the form builder.
FIELD_KINDS: tuple[str, ...] = ("text", "number", "select", "sheet", "column")

_MISSING = object()

_STATISTICS_OPERATIONS: tuple[str, ...] = (
    "Independent t-test",
    "Paired t-test",
    "One-sample t-test",
    "One-way ANOVA",
    "Correlation (Pearson)",
    "Correlation (Spearman)",
    "Correlation matrix",
    "Histogram",
)


@dataclass
class AnalysisField:
    """One input control on an analysis form."""

    name: str
    label: str
    kind: str = "text"
    default: Any = None
    options: tuple[tuple[str, str], ...] = ()
    value: Any = None
    tooltip: str = ""
    placeholder: str | None = None
    minimum: float | None = None
    maximum: float | None = None
    step: float | None = None

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("analysis field name must be non-empty")
        if self.kind not in FIELD_KINDS:
            raise ValueError(
                f"unknown field kind {self.kind!r}; "
                f"expected one of {', '.join(FIELD_KINDS)}"
            )
        normalized: list[tuple[str, str]] = []
        for option in self.options or ():
            if isinstance(option, Mapping):
                opt_value = option.get("value", "")
                opt_label = option.get("label", opt_value)
                normalized.append((str(opt_value), str(opt_label)))
            elif isinstance(option, (tuple, list)) and len(option) == 2:
                normalized.append((str(option[0]), str(option[1])))
            else:
                normalized.append((str(option), str(option)))
        self.options = tuple(normalized)

    def value_for(self, override: Any = _MISSING) -> Any:
        """Return ``override`` when supplied, else the current/default value."""
        if override is not _MISSING:
            return override
        if self.value is not None:
            return self.value
        return self.default

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "label": self.label,
            "kind": self.kind,
            "default": self.default,
            "options": [
                {"value": opt_value, "label": opt_label}
                for opt_value, opt_label in self.options
            ],
            "value": self.value,
            "tooltip": self.tooltip,
            "placeholder": self.placeholder,
            "minimum": self.minimum,
            "maximum": self.maximum,
            "step": self.step,
        }


@dataclass
class AnalysisFormSpec:
    """Description of one analysis tool and its form fields."""

    id: str
    label: str
    description: str
    action: str = "analysis.run"
    fields: list[AnalysisField] = field(default_factory=list)
    submit_label: str = "Run"
    result_node_id: str | None = None

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("analysis tool id must be non-empty")
        names = [fld.name for fld in self.fields]
        if len(names) != len(set(names)):
            raise ValueError(f"duplicate field names in analysis tool {self.id!r}")
        if self.result_node_id is None:
            self.result_node_id = f"analysis-result-{self.id}"

    @property
    def run_action(self) -> str:
        """Structured action emitted by the form's run button."""
        return f"{self.action}:{self.id}"

    def field(self, name: str) -> AnalysisField | None:
        for fld in self.fields:
            if fld.name == name:
                return fld
        return None

    def field_node_id(self, field_name: str) -> str:
        """Stable element id the frontend can patch after form state changes."""
        return f"analysis-{self.id}-{field_name}"

    def to_nodes(
        self,
        *,
        values: Mapping[str, Any] | None = None,
        sheet_options: Any = None,
        column_options: Any = None,
    ) -> list[Any]:
        """Build the field control nodes (``gpui_toolkit.ui`` imported lazily)."""
        from gpui_toolkit import ui

        overrides = dict(values or {})
        nodes: list[Any] = []
        for fld in self.fields:
            override = overrides.get(fld.name, _MISSING)
            value = fld.value_for(override)
            node_id = self.field_node_id(fld.name)
            nodes.append(
                _build_field_node(
                    ui,
                    fld,
                    node_id,
                    value,
                    tool_id=self.id,
                    sheet_options=sheet_options,
                    column_options=column_options,
                )
            )
        return nodes

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "description": self.description,
            "action": self.action,
            "run_action": self.run_action,
            "fields": [fld.to_dict() for fld in self.fields],
            "submit_label": self.submit_label,
            "result_node_id": self.result_node_id,
        }


def _build_field_node(
    ui: Any,
    fld: AnalysisField,
    node_id: str,
    value: Any,
    *,
    tool_id: str = "",
    sheet_options: Any = None,
    column_options: Any = None,
) -> Any:
    """Turn one :class:`AnalysisField` into a GPUI UI node."""
    help_text = fld.tooltip or None
    field_action = f"ui.analysis_field:{tool_id}:{fld.name}" if tool_id else None
    if fld.kind == "number":
        rendered: Any = "" if value is None or value == "" else value
        return ui.number_input(
            id=node_id,
            value=rendered,
            label=fld.label,
            minimum=fld.minimum,
            maximum=fld.maximum,
            step=fld.step,
            help=help_text,
            action=field_action,
            commit_action=field_action,
        )
    if fld.kind == "text":
        return ui.text_input(
            id=node_id,
            value="" if value is None else str(value),
            label=fld.label,
            placeholder=fld.placeholder,
            help=help_text,
            action=field_action,
            commit_action=field_action,
        )

    # select / sheet / column all render as a select control.
    if fld.kind == "sheet":
        raw_options = sheet_options if sheet_options is not None else fld.options
    elif fld.kind == "column":
        raw_options = _column_options_for(column_options, fld.name, fld.options)
    else:
        raw_options = fld.options
    options = _normalize_select_options(raw_options)
    if not options:
        options = [{"value": "", "label": "Select…"}]
    return ui.select(
        id=node_id,
        value="" if value is None else value,
        options=options,
        label=fld.label,
        help=help_text,
        action=field_action,
    )


def _normalize_select_options(options: Any) -> list[dict[str, Any]]:
    if options is None:
        return []
    items = options.items() if isinstance(options, Mapping) else options
    normalized: list[dict[str, Any]] = []
    for item in items:
        if isinstance(item, Mapping):
            opt_value = item.get("value", "")
            opt_label = item.get("label", opt_value)
            normalized.append({"value": opt_value, "label": opt_label})
        elif isinstance(item, (tuple, list)) and len(item) == 2:
            normalized.append({"value": item[0], "label": str(item[1])})
        else:
            normalized.append({"value": item, "label": str(item)})
    return normalized


def _column_options_for(
    column_options: Any, field_name: str, fallback: tuple[tuple[str, str], ...]
) -> Any:
    if column_options is None:
        return fallback
    if callable(column_options):
        return column_options(field_name)
    if isinstance(column_options, Mapping):
        return column_options.get(field_name, fallback)
    return column_options


def _sheet_field() -> AnalysisField:
    return AnalysisField(
        name="sheet",
        label="Worksheet",
        kind="sheet",
        default="",
        tooltip="Source worksheet, as Book/Sheet.",
    )


def _column_field(name: str, label: str, *, tooltip: str = "") -> AnalysisField:
    return AnalysisField(
        name=name,
        label=label,
        kind="column",
        default="",
        tooltip=tooltip,
    )


def _range_field(name: str, label: str, placeholder: str) -> AnalysisField:
    return AnalysisField(
        name=name,
        label=label,
        kind="number",
        default=None,
        tooltip=placeholder.capitalize() + ".",
        placeholder=placeholder,
    )


def _make_tools() -> dict[str, AnalysisFormSpec]:
    specs = [
        AnalysisFormSpec(
            id="descriptive",
            label="Descriptive Statistics",
            description=(
                "Summary statistics (N, mean, SD, range and quartiles) for one "
                "or more worksheet columns."
            ),
            fields=[
                _sheet_field(),
                AnalysisField(
                    name="columns",
                    label="Columns",
                    kind="text",
                    default="",
                    tooltip=(
                        "Comma-separated column names; blank = every column in "
                        "the sheet."
                    ),
                    placeholder="blank = all columns",
                ),
            ],
            submit_label="Summarize",
        ),
        AnalysisFormSpec(
            id="regression",
            label="Regression",
            description="Linear or polynomial least-squares fit over an optional X range.",
            fields=[
                _sheet_field(),
                AnalysisField(
                    name="mode",
                    label="Model",
                    kind="select",
                    default="linear",
                    options=(("linear", "Linear"), ("polynomial", "Polynomial")),
                ),
                AnalysisField(
                    name="degree",
                    label="Polynomial degree",
                    kind="number",
                    default=2,
                    minimum=2,
                    maximum=10,
                    step=1,
                    tooltip="Degree used when Model is Polynomial.",
                ),
                _column_field("x", "X column", tooltip="X data column."),
                _column_field("y", "Y column", tooltip="Y data column."),
                _range_field("x_min", "Fit region: X from", "blank = from first point"),
                _range_field("x_max", "Fit region: X to", "blank = to last point"),
            ],
            submit_label="Run Regression",
        ),
        AnalysisFormSpec(
            id="fit",
            label="Nonlinear Curve Fit",
            description=(
                "Fit a built-in nonlinear model with lmfit, optionally weighted "
                "by a Y error column and restricted to an X range."
            ),
            fields=[
                _sheet_field(),
                AnalysisField(
                    name="model",
                    label="Model",
                    kind="select",
                    default="Gaussian",
                    options=tuple(
                        (model_name, model_name)
                        for model_name in fitting.available_models()
                    ),
                ),
                _column_field("x", "X column", tooltip="X data column."),
                _column_field("y", "Y column", tooltip="Y data column."),
                _column_field(
                    "yerr",
                    "Y error column",
                    tooltip="Optional YErr column for weighted fitting.",
                ),
                _range_field("x_min", "Fit region: X from", "blank = from first point"),
                _range_field("x_max", "Fit region: X to", "blank = to last point"),
            ],
            submit_label="Fit",
        ),
        AnalysisFormSpec(
            id="peaks",
            label="Peak Analysis",
            description=(
                "Find peaks, report position/height/prominence/FWHM, and "
                "optionally integrate each peak area."
            ),
            fields=[
                _sheet_field(),
                _column_field("x", "X column", tooltip="X data column."),
                _column_field("y", "Y column", tooltip="Y data column."),
                AnalysisField(
                    name="prominence",
                    label="Min prominence",
                    kind="number",
                    default=None,
                    tooltip="Blank = all local maxima.",
                    placeholder="blank = all local maxima",
                ),
                AnalysisField(
                    name="distance",
                    label="Min distance",
                    kind="number",
                    default=None,
                    tooltip="Minimum spacing in samples; blank = no minimum spacing.",
                    placeholder="blank = no minimum spacing",
                ),
                AnalysisField(
                    name="integrate",
                    label="Integrate area per peak",
                    kind="select",
                    default="false",
                    options=(("false", "No"), ("true", "Yes")),
                    tooltip=(
                        "Trapezoidal area between each peak's prominence bases "
                        "(local valleys), with the minimum subtracted as baseline."
                    ),
                ),
            ],
            submit_label="Find Peaks",
        ),
        AnalysisFormSpec(
            id="deconvolution",
            label="Peak Deconvolution",
            description="Fit a sum of overlapping Gaussian or Lorentzian peaks.",
            fields=[
                _sheet_field(),
                AnalysisField(
                    name="kind",
                    label="Peak shape",
                    kind="select",
                    default="gaussian",
                    options=(
                        ("gaussian", "Gaussian"),
                        ("lorentzian", "Lorentzian"),
                    ),
                ),
                AnalysisField(
                    name="centers",
                    label="Peak centres",
                    kind="text",
                    default="",
                    tooltip=(
                        "Approximate peak centres (comma-separated); blank = "
                        "auto-detect."
                    ),
                    placeholder="comma-separated; blank = auto-detect",
                ),
                _column_field("x", "X column", tooltip="X data column."),
                _column_field("y", "Y column", tooltip="Y data column."),
            ],
            submit_label="Deconvolve",
        ),
        AnalysisFormSpec(
            id="signal",
            label="Signal Processing",
            description=(
                "Smooth, filter, compute an FFT spectrum, differentiate, "
                "integrate, interpolate, or correct a baseline."
            ),
            fields=[
                _sheet_field(),
                AnalysisField(
                    name="operation",
                    label="Operation",
                    kind="select",
                    default=signal.operations()[0],
                    options=tuple(
                        (operation, operation) for operation in signal.operations()
                    ),
                ),
                _column_field("x", "X column", tooltip="X data column."),
                _column_field("y", "Y column", tooltip="Y data column."),
                AnalysisField(
                    name="window",
                    label="Window / degree",
                    kind="number",
                    default=11,
                    minimum=2,
                    maximum=1001,
                    step=1,
                    tooltip="Window size (smoothing/median/rolling ball) or degree.",
                ),
                AnalysisField(
                    name="order",
                    label="Order",
                    kind="number",
                    default=3,
                    minimum=1,
                    maximum=9,
                    step=1,
                    tooltip="Polynomial/filter/derivative order.",
                ),
                AnalysisField(
                    name="cutoff",
                    label="Cutoff",
                    kind="number",
                    default=1.0,
                    minimum=0.0,
                    tooltip="Butterworth cutoff frequency in X units.",
                ),
                AnalysisField(
                    name="points",
                    label="Interpolation points",
                    kind="number",
                    default=200,
                    minimum=2,
                    maximum=100000,
                    step=1,
                    tooltip="Output sample count for Interpolate.",
                ),
                AnalysisField(
                    name="baseline_method",
                    label="Baseline method",
                    kind="select",
                    default=signal.BASELINE_METHODS[0],
                    options=tuple(
                        (method, method) for method in signal.BASELINE_METHODS
                    ),
                    tooltip="Used when Operation is a Baseline operation.",
                ),
                AnalysisField(
                    name="lam",
                    label="Lambda (ALS)",
                    kind="number",
                    default=1e5,
                    minimum=1.0,
                    tooltip="ALS smoothness penalty.",
                ),
            ],
            submit_label="Run Signal Operation",
        ),
        AnalysisFormSpec(
            id="slope",
            label="Slope over X Range",
            description="Linear fit and slope of Y against X between two X bounds.",
            fields=[
                _sheet_field(),
                _column_field("x", "X column", tooltip="X data column."),
                _column_field("y", "Y column", tooltip="Y data column."),
                _range_field("x0", "X from", "blank = from first point"),
                _range_field("x1", "X to", "blank = to last point"),
            ],
            submit_label="Measure Slope",
        ),
        AnalysisFormSpec(
            id="statistics",
            label="Statistics",
            description=(
                "t-tests, one-way ANOVA, Pearson/Spearman correlation, a "
                "correlation matrix, or a histogram."
            ),
            fields=[
                _sheet_field(),
                AnalysisField(
                    name="operation",
                    label="Test",
                    kind="select",
                    default=_STATISTICS_OPERATIONS[0],
                    options=tuple(
                        (operation, operation) for operation in _STATISTICS_OPERATIONS
                    ),
                ),
                _column_field(
                    "a",
                    "Column A",
                    tooltip="First Y column (sample for the one-sample t-test).",
                ),
                _column_field("b", "Column B", tooltip="Second Y column."),
                AnalysisField(
                    name="popmean",
                    label="Population mean",
                    kind="number",
                    default=0.0,
                    tooltip="Used by the one-sample t-test.",
                ),
                AnalysisField(
                    name="bins",
                    label="Histogram bins",
                    kind="number",
                    default=10,
                    minimum=2,
                    maximum=1000,
                    step=1,
                    tooltip="Number of bins for Histogram.",
                ),
                AnalysisField(
                    name="columns",
                    label="Columns (ANOVA / matrix)",
                    kind="text",
                    default="",
                    tooltip=(
                        "Comma-separated Y column names for ANOVA groups or the "
                        "correlation matrix; blank = defaults."
                    ),
                    placeholder="comma-separated; blank = defaults",
                ),
            ],
            submit_label="Compute",
        ),
        AnalysisFormSpec(
            id="batch_stats",
            label="Batch Statistics",
            description=(
                "One summary row per numeric column across every sheet in the project."
            ),
            fields=[],
            submit_label="Summarize Project",
        ),
    ]
    return {spec.id: spec for spec in specs}


#: Analysis tools keyed by their stable id.
ANALYSIS_TOOLS: dict[str, AnalysisFormSpec] = _make_tools()


def get_tool(tool_id: str) -> AnalysisFormSpec:
    """Look up an analysis tool spec, raising a helpful error when unknown."""
    try:
        return ANALYSIS_TOOLS[tool_id]
    except KeyError:
        known = ", ".join(ANALYSIS_TOOLS)
        raise KeyError(
            f"unknown analysis tool {tool_id!r}; known tools: {known}"
        ) from None


def build_analysis_panel(
    tool_id: str,
    *,
    values: Mapping[str, Any] | None = None,
    sheet_options: Any = None,
    column_options: Any = None,
) -> Any:
    """Build the GPUI panel tree for one analysis tool.

    The result is a ``gpui_toolkit.ui.Node`` (wrapped in a ``vstack``/``card``)
    whose field elements have ids ``analysis-<tool>-<field>``, whose run button
    emits ``analysis.run:<tool>``, and whose result slot is
    ``analysis-result-<tool>``. ``gpui_toolkit`` is imported lazily here.
    """
    from gpui_toolkit import ui

    spec = get_tool(tool_id)
    title_id = f"analysis-{spec.id}-title"
    description_id = f"analysis-{spec.id}-description"
    header = ui.vstack(
        [
            ui.heading(spec.label, level=2, id=title_id),
            ui.text(spec.description, tone="muted", id=description_id),
        ],
        gap=2,
        id=f"analysis-{spec.id}-header",
    )
    children: list[Any] = [header, ui.divider(id=f"analysis-{spec.id}-divider")]
    children.extend(
        spec.to_nodes(
            values=values,
            sheet_options=sheet_options,
            column_options=column_options,
        )
    )
    children.append(
        ui.button(
            spec.submit_label,
            id=f"analysis-{spec.id}-run",
            action=spec.run_action,
        )
    )
    result_id = spec.result_node_id or f"analysis-result-{spec.id}"
    children.append(
        ui.empty_state(
            "No result yet",
            description="Run the analysis to see its report.",
            id=result_id,
        )
    )
    card = ui.card(children, id=f"analysis-{spec.id}-card")
    return ui.vstack([card], gap=0, id=f"analysis-{spec.id}-panel")


def build_analysis_panel_spec(
    tool_id: str,
    *,
    values: Mapping[str, Any] | None = None,
    sheet_options: Any = None,
    column_options: Any = None,
) -> Any:
    """Alias of :func:`build_analysis_panel` returning the declarative panel."""
    return build_analysis_panel(
        tool_id,
        values=values,
        sheet_options=sheet_options,
        column_options=column_options,
    )


def build_result_panel(
    title: str,
    columns: Any,
    rows: Any,
    *,
    notes: str | None = None,
) -> Any:
    """Build a result table panel as a ``gpui_toolkit.ui`` vstack.

    Uses the legacy declarative ``ui.table(headers=..., rows=...)`` builder,
    which needs no ``gpui_toolkit.data.Dataset`` and serializes through
    ``Node.to_spec()`` to plain JSON.
    """
    from gpui_toolkit import ui

    headers = [str(column) for column in columns]
    normalized_rows = [[str(cell) for cell in row] for row in rows]
    if not headers and normalized_rows:
        width = max(len(row) for row in normalized_rows)
        headers = [f"Column {index + 1}" for index in range(width)]
    children: list[Any] = [ui.heading(str(title), level=3, id="analysis-result-title")]
    if headers or normalized_rows:
        children.append(
            ui.table(
                headers=headers,
                rows=normalized_rows,
                id="analysis-result-table",
            )
        )
    else:
        children.append(
            ui.text("No result data.", tone="muted", id="analysis-result-empty")
        )
    if notes:
        children.append(ui.text(str(notes), tone="muted", id="analysis-result-notes"))
    return ui.vstack(children, gap=8, id="analysis-result-panel")


def parse_analysis_action(action: str) -> tuple[str, dict[str, str]]:
    """Parse ``analysis.run:<tool>[?key=value&...]`` into ``(tool_id, params)``."""
    if not isinstance(action, str) or not action.strip():
        raise ValueError("analysis action must be a non-empty string")
    text = action.strip()
    prefix = "analysis.run"
    if not text.startswith(prefix):
        raise ValueError(
            f"not an analysis action: {action!r}; expected 'analysis.run:<tool>'"
        )
    suffix = text[len(prefix) :]
    if not suffix:
        raise ValueError(
            f"analysis action {action!r} is missing a tool id; "
            "expected 'analysis.run:<tool>'"
        )
    if suffix[0] not in ":/":
        raise ValueError(
            f"not an analysis action: {action!r}; expected 'analysis.run:<tool>'"
        )
    rest = suffix[1:]
    tool_part, _, query = rest.partition("?")
    tool_id = tool_part.strip().strip("/")
    if not tool_id:
        raise ValueError(f"analysis action {action!r} is missing a tool id")
    params: dict[str, str] = {}
    if query:
        for key, values in parse_qs(query, keep_blank_values=True).items():
            if values:
                params[key] = values[-1]
    return tool_id, params


def tool_for_action(action: str) -> AnalysisFormSpec:
    """Resolve the analysis tool spec targeted by an action string."""
    if action in ANALYSIS_TOOLS:
        return ANALYSIS_TOOLS[action]
    tool_id, _params = parse_analysis_action(action)
    return get_tool(tool_id)


def _coerce_number(value: Any, fld: AnalysisField, *, name: str) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None if fld.default is None else fld.default
        try:
            number = float(text)
        except ValueError as exc:
            raise ValueError(
                f"parameter {name!r} must be a number, got {value!r}"
            ) from exc
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
    else:
        raise ValueError(f"parameter {name!r} must be a number, got {value!r}")
    if fld.minimum is not None and number < fld.minimum:
        raise ValueError(f"parameter {name!r} must be >= {fld.minimum:g}")
    if fld.maximum is not None and number > fld.maximum:
        raise ValueError(f"parameter {name!r} must be <= {fld.maximum:g}")
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if fld.step == 1 and number.is_integer():
        return int(number)
    return number


def _coerce_select(value: Any, fld: AnalysisField, *, name: str) -> Any:
    if isinstance(value, bool):
        value = "true" if value else "false"
    if value is None:
        value = fld.default
    text = "" if value is None else str(value)
    if fld.options:
        allowed = [opt_value for opt_value, _label in fld.options]
        if text in allowed:
            return text
        lowered = {opt_value.lower(): opt_value for opt_value in allowed}
        if text.lower() in lowered:
            return lowered[text.lower()]
        raise ValueError(
            f"parameter {name!r} must be one of {', '.join(allowed)}; got {value!r}"
        )
    return text


def _coerce_params(
    spec: AnalysisFormSpec, raw: Mapping[str, Any] | None
) -> dict[str, Any]:
    provided = dict(raw or {})
    fields = {fld.name: fld for fld in spec.fields}
    unknown = sorted(set(provided) - set(fields))
    if unknown:
        allowed = ", ".join(fields) or "(none)"
        raise ValueError(
            f"unknown parameter(s) for {spec.id}: {', '.join(unknown)}; "
            f"allowed: {allowed}"
        )
    values: dict[str, Any] = {}
    for name, fld in fields.items():
        value = provided.get(name, fld.default)
        if fld.kind == "number":
            values[name] = _coerce_number(value, fld, name=name)
        elif fld.kind == "select":
            values[name] = _coerce_select(value, fld, name=name)
        elif fld.kind == "text":
            if isinstance(value, (list, tuple)):
                values[name] = list(value)
            elif value is None:
                values[name] = ""
            else:
                values[name] = str(value)
        elif fld.kind == "sheet":
            if isinstance(value, Worksheet) or value is None:
                values[name] = "" if value is None else value
            else:
                values[name] = str(value)
        else:  # column
            values[name] = "" if value is None else value
    return values


def _resolve_sheet(project: Project, reference: Any) -> Worksheet:
    if isinstance(reference, Worksheet):
        return reference
    if reference:
        ref = str(reference)
        if "/" in ref:
            sheet = project.sheet(ref)
            if sheet is not None:
                return sheet
        matches = [
            sheet
            for book in project.workbooks
            for sheet in book.sheets
            if sheet.name == ref
        ]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise ValueError(
                f"worksheet {ref!r} is ambiguous; use a 'Book/Sheet' reference"
            )
        raise ValueError(f"worksheet {ref!r} not found")
    sheets = [sheet for book in project.workbooks for sheet in book.sheets]
    if not sheets:
        raise ValueError("project has no worksheets")
    for sheet in sheets:
        if any(column.has_values and column.is_numeric for column in sheet.columns):
            return sheet
    return sheets[0]


def _parse_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        return [
            part.strip() for part in text.replace(";", ",").split(",") if part.strip()
        ]
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    text = str(value).strip()
    return [text] if text else []


def _parse_centers(value: Any) -> list[float]:
    centers: list[float] = []
    for part in _parse_list(value):
        try:
            centers.append(float(part))
        except ValueError as exc:
            raise ValueError(f"invalid peak centre {part!r}") from exc
    return centers


def _array_for(
    sheet: Worksheet,
    name: Any,
    *,
    default_type: ColumnType | None = None,
    required: bool = True,
) -> Any:
    text = "" if name is None else str(name).strip()
    column = sheet.column(text) if text else None
    if column is None and not text and default_type is not None:
        for candidate in sheet.columns:
            if candidate.col_type == default_type and candidate.is_numeric:
                column = candidate
                break
    if column is None:
        if not required:
            return None
        if text:
            raise ValueError(f"column {text!r} not found in worksheet {sheet.name!r}")
        kind = default_type.value if default_type is not None else "data"
        raise ValueError(
            f"no {kind} column selected or found in worksheet {sheet.name!r}"
        )
    return column.float_data()


def _dispatch_descriptive(sheet: Worksheet, params: dict[str, Any]) -> AnalysisResult:
    names = _parse_list(params["columns"]) or [column.name for column in sheet.columns]
    return descriptive.summarize_columns(sheet, names)


def _dispatch_regression(sheet: Worksheet, params: dict[str, Any]) -> AnalysisResult:
    x = _array_for(sheet, params["x"], default_type=ColumnType.X)
    y = _array_for(sheet, params["y"], default_type=ColumnType.Y)
    if params["mode"] == "polynomial":
        return regression.polynomial_fit(
            x,
            y,
            int(params["degree"]),
            x_min=params["x_min"],
            x_max=params["x_max"],
        )
    return regression.linear_fit(
        x,
        y,
        x_min=params["x_min"],
        x_max=params["x_max"],
    )


def _dispatch_fit(sheet: Worksheet, params: dict[str, Any]) -> AnalysisResult:
    x = _array_for(sheet, params["x"], default_type=ColumnType.X)
    y = _array_for(sheet, params["y"], default_type=ColumnType.Y)
    yerr = None
    if params["yerr"]:
        yerr = _array_for(
            sheet,
            params["yerr"],
            default_type=ColumnType.YERR,
            required=False,
        )
    return fitting.fit_model(
        params["model"],
        x,
        y,
        yerr=yerr,
        x_min=params["x_min"],
        x_max=params["x_max"],
    )


def _dispatch_peaks(sheet: Worksheet, params: dict[str, Any]) -> AnalysisResult:
    x = _array_for(sheet, params["x"], default_type=ColumnType.X)
    y = _array_for(sheet, params["y"], default_type=ColumnType.Y)
    return peaks.find_peaks_result(
        x,
        y,
        prominence=params["prominence"],
        distance=params["distance"],
        integrate=params["integrate"] == "true",
    )


def _dispatch_deconvolution(sheet: Worksheet, params: dict[str, Any]) -> AnalysisResult:
    x = _array_for(sheet, params["x"], default_type=ColumnType.X)
    y = _array_for(sheet, params["y"], default_type=ColumnType.Y)
    centers = _parse_centers(params["centers"])
    if centers:
        return deconvolution.deconvolve(x, y, centers, kind=params["kind"])
    return deconvolution.deconvolve_auto(x, y, kind=params["kind"])


def _dispatch_signal(sheet: Worksheet, params: dict[str, Any]) -> AnalysisResult:
    x = _array_for(sheet, params["x"], default_type=ColumnType.X)
    y = _array_for(sheet, params["y"], default_type=ColumnType.Y)
    operation = params["operation"]
    baseline_method = (
        params["baseline_method"] if operation.startswith("Baseline") else None
    )
    return signal.run_operation(
        operation,
        x,
        y,
        window=int(params["window"]),
        order=int(params["order"]),
        cutoff=float(params["cutoff"]),
        points=int(params["points"]),
        lam=float(params["lam"]),
        baseline_method=baseline_method,
    )


def _dispatch_slope(sheet: Worksheet, params: dict[str, Any]) -> AnalysisResult:
    x = _array_for(sheet, params["x"], default_type=ColumnType.X)
    y = _array_for(sheet, params["y"], default_type=ColumnType.Y)
    return ranged.slope_between(x, y, x0=params["x0"], x1=params["x1"])


def _dispatch_statistics(sheet: Worksheet, params: dict[str, Any]) -> AnalysisResult:
    operation = params["operation"]
    if operation == "One-sample t-test":
        a = _array_for(sheet, params["a"], default_type=ColumnType.Y)
        return statistics.ttest_1samp(a, float(params["popmean"]))
    if operation == "One-way ANOVA":
        names = _parse_list(params["columns"])
        if names:
            groups = [
                _array_for(sheet, name, default_type=ColumnType.Y) for name in names
            ]
        else:
            groups = [
                _array_for(sheet, params["a"], default_type=ColumnType.Y),
                _array_for(sheet, params["b"], default_type=ColumnType.Y),
            ]
        return statistics.anova_oneway(groups)
    if operation == "Correlation matrix":
        names = _parse_list(params["columns"]) or [
            column.name
            for column in sheet.columns
            if column.col_type == ColumnType.Y and column.is_numeric
        ]
        if not names:
            raise ValueError("no Y columns available for the correlation matrix")
        columns = [_array_for(sheet, name, default_type=ColumnType.Y) for name in names]
        return statistics.correlation_matrix(names, columns)
    if operation == "Histogram":
        a = _array_for(sheet, params["a"], default_type=ColumnType.Y)
        return statistics.histogram(a, bins=int(params["bins"]))
    a = _array_for(sheet, params["a"], default_type=ColumnType.Y)
    b = _array_for(sheet, params["b"], default_type=ColumnType.Y)
    if operation == "Independent t-test":
        return statistics.ttest_ind(a, b)
    if operation == "Paired t-test":
        return statistics.ttest_rel(a, b)
    if operation == "Correlation (Pearson)":
        return statistics.correlation(a, b, method="pearson")
    if operation == "Correlation (Spearman)":
        return statistics.correlation(a, b, method="spearman")
    raise ValueError(f"unknown statistics operation {operation!r}")


def run_analysis_action(
    action: str,
    project: Project,
    params: Mapping[str, Any] | None = None,
) -> AnalysisResult:
    """Validate parameters and run the analysis tool targeted by ``action``.

    ``action`` is ``analysis.run:<tool>`` (optionally with a query string), or
    a bare tool id. Explicit ``params`` override query-string values. Field
    names, select options, numeric bounds and column references are validated
    before delegating to :mod:`graphmatrix.core.analysis`.
    """
    if action in ANALYSIS_TOOLS:
        tool_id = action
        action_params: dict[str, str] = {}
    else:
        tool_id, action_params = parse_analysis_action(action)
    spec = get_tool(tool_id)
    merged: dict[str, Any] = {**action_params, **dict(params or {})}
    coerced = _coerce_params(spec, merged)
    if tool_id == "batch_stats":
        return descriptive.batch_summary(project)
    sheet = _resolve_sheet(project, coerced["sheet"])
    if tool_id == "descriptive":
        return _dispatch_descriptive(sheet, coerced)
    if tool_id == "regression":
        return _dispatch_regression(sheet, coerced)
    if tool_id == "fit":
        return _dispatch_fit(sheet, coerced)
    if tool_id == "peaks":
        return _dispatch_peaks(sheet, coerced)
    if tool_id == "deconvolution":
        return _dispatch_deconvolution(sheet, coerced)
    if tool_id == "signal":
        return _dispatch_signal(sheet, coerced)
    if tool_id == "slope":
        return _dispatch_slope(sheet, coerced)
    if tool_id == "statistics":
        return _dispatch_statistics(sheet, coerced)
    raise NotImplementedError(
        f"analysis tool {tool_id!r} has no dispatch implementation"
    )


__all__ = [
    "ANALYSIS_TOOLS",
    "FIELD_KINDS",
    "AnalysisField",
    "AnalysisFormSpec",
    "build_analysis_panel",
    "build_analysis_panel_spec",
    "build_result_panel",
    "get_tool",
    "parse_analysis_action",
    "run_analysis_action",
    "tool_for_action",
]
