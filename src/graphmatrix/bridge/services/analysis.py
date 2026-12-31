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
    for group in groups:
        for tool in group["tools"]:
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
    return out


__all__ = ["analysis_tool_schemas"]
