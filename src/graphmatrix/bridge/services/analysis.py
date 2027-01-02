"""Analysis schema adapters built on the core-owned schemas."""

from __future__ import annotations

import contextlib
from typing import Any


def analysis_tool_schemas(runtime: Any) -> list[dict[str, Any]]:
    from graphmatrix.core.schemas import analysis_tool_schema

    groups = runtime.demo["analysis"]["groups"]
    out: list[dict[str, Any]] = []
    default_sheet = runtime._default_sheet_label()
    x_default, y_default = "X", "Y"
    if not runtime.demo_mode:
        with contextlib.suppress(Exception):
            sheet = runtime._sheet()
            if sheet.columns:
                x_col = next(
                    (c for c in sheet.columns if c.col_type.value == "X"),
                    sheet.columns[0],
                )
                y_col = next(
                    (
                        c
                        for c in sheet.columns
                        if c is not x_col and c.col_type.value == "Y"
                    ),
                    sheet.columns[1] if len(sheet.columns) > 1 else x_col,
                )
                x_default, y_default = x_col.name, y_col.name
    seen: set[str] = set()
    for group in groups:
        for tool in group["tools"]:
            seen.add(str(tool["id"]))
            out.append(
                analysis_tool_schema(
                    tool["id"],
                    title=tool["name"],
                    icon=tool["icon"],
                    group=group["label"],
                    default_sheet=default_sheet,
                    x_default=x_default,
                    y_default=y_default,
                )
            )
    # v0.2.0: expose core-owned tools not present in the static demo groups.
    from graphmatrix.core.schemas import ANALYSIS_TOOL_IDS

    extra_meta = {
        "surface_fit": ("3D surface fit", "layers", "3D analysis"),
        "grouped_stats": ("Grouped statistics", "chart-column", "Statistics"),
    }
    for tool_id in ANALYSIS_TOOL_IDS:
        if tool_id in seen:
            continue
        title, icon, group_label = extra_meta.get(
            tool_id, (tool_id.replace("_", " ").title(), "flask-conical", "Analysis")
        )
        out.append(
            analysis_tool_schema(
                tool_id,
                title=title,
                icon=icon,
                group=group_label,
                default_sheet=default_sheet,
                x_default=x_default,
                y_default=y_default,
            )
        )
    return out


__all__ = ["analysis_tool_schemas"]
