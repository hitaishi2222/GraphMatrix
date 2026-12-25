"""Tests for the Qt-free GPUI console runtime."""

from __future__ import annotations

from datetime import datetime

import numpy as np

from graphmatrix.core.model import Project
from graphmatrix.gpui.console_runtime import MAX_TRANSCRIPT_LINES, ConsoleRuntime


def make_runtime() -> ConsoleRuntime:
    return ConsoleRuntime(Project("Demo"))


def test_existing_execute_history_transcript_and_clear():
    rt = make_runtime()
    assert rt.execute("print('hi', 1 + 3)") == "executed"
    assert "hi 4" in rt.transcript
    assert rt.history == ["print('hi', 1 + 3)"]
    rt.write("extra line")
    assert "extra line" in rt.transcript
    rt.clear()
    assert rt.output == []
    assert rt.transcript == ""


def test_existing_buffer_incomplete_and_error():
    rt = make_runtime()
    assert rt.execute("x = (") == "incomplete"
    assert rt.execute("1 + 2)") == "executed"
    assert rt.locals["x"] == 3
    assert rt.run_count == 1
    assert rt.execute("if True print(1)") == "error"
    assert "[error]" in rt.transcript
    assert rt.buffer == ""


def test_run_script_executes_with_namespace_and_timing():
    rt = make_runtime()
    ok = rt.run_script("value = 21 * 2\nprint('script', value)")
    assert ok is True
    assert rt.locals["value"] == 42
    assert "script 42" in rt.transcript
    assert rt.run_count == 1
    assert rt.last_run_ms >= 0.1
    assert rt.last_run_commands == 2
    assert rt.last_source == "value = 21 * 2\nprint('script', value)"


def test_run_script_failure_returns_false_and_records_error():
    rt = make_runtime()
    assert rt.run_script("raise RuntimeError('boom')") is False
    assert "[error]" in rt.transcript
    assert rt.run_count == 1
    assert rt.last_status == "error"


def test_execute_timing_run_count_and_result_capture():
    rt = make_runtime()
    started = rt.session_started_at
    assert isinstance(started, datetime)
    assert rt.python_version.startswith("Python ")
    assert rt.namespace_label() == "Demo namespace"
    assert rt.execute("6 * 7") == "executed"
    assert rt.last_result == "42"
    assert rt.run_count == 1
    assert rt.last_run_ms >= 0.1
    assert rt.last_run_commands == 1
    assert rt.last_source == "6 * 7"
    assert rt.last_status == "executed"
    assert "42" in rt.transcript
    rt.execute("y = 5")
    assert rt.last_result is None
    assert rt.run_count == 2
    assert rt.buffer == ""


def test_variables_summary_details_and_exclusions():
    rt = make_runtime()
    rt.locals["_private"] = 1
    rt.locals["__dunder__"] = object()
    rt.locals["count"] = 4
    rt.locals["mapping"] = {"a": 1, "b": 2, "c": 3, "d": 4}
    rt.locals["arr"] = np.zeros((240,))
    rt.locals["text"] = "x" * 80
    rt.locals["weird"] = object()
    rows = rt.variables_summary(limit=100)
    names = [row["name"] for row in rows]
    assert "_private" not in names
    assert "__dunder__" not in names
    assert not any(name.startswith("_") for name in names)
    # api is displayed last by design.
    assert names[-1] == "api"
    by_name = {row["name"]: row for row in rows}
    assert by_name["api"] == {
        "name": "api",
        "type": "GraphMatrixAPI",
        "detail": "GraphMatrixAPI",
    }
    assert by_name["count"]["type"] == "int"
    assert by_name["count"]["detail"] == "4"
    assert by_name["mapping"]["detail"] == "dict(4)"
    assert by_name["arr"]["type"] == "ndarray"
    assert by_name["arr"]["detail"] == "ndarray (240,)"
    assert by_name["np"]["type"] == "module"
    assert by_name["np"]["detail"] == "module · numpy"
    assert by_name["text"]["type"] == "str"
    assert len(by_name["text"]["detail"]) <= 32
    assert by_name["text"]["detail"].endswith("…")
    assert by_name["weird"]["type"] == "object"
    assert by_name["weird"]["detail"].startswith("<object object at")
    assert len(rt.variables_summary(limit=3)) == 3
    assert rt.variables_summary(limit=0) == []


def test_variables_summary_never_raises_on_exotic_objects():
    class BadRepr:
        def __repr__(self):
            raise RuntimeError("nope")

    rt = make_runtime()
    rt.locals["bad"] = BadRepr()
    rows = {row["name"]: row for row in rt.variables_summary(limit=100)}
    assert rows["bad"]["type"] == "BadRepr"
    assert rows["bad"]["detail"] == "<BadRepr>"


def test_suggestions_api_methods_and_prefix_filter():
    rt = make_runtime()
    api_suggestions = rt.suggestions("api.", limit=100)
    assert api_suggestions
    assert all(item["kind"] == "method" for item in api_suggestions)
    labels = [item["label"] for item in api_suggestions]
    assert "api.create_graph(" in labels
    assert "api.add_column(" in labels
    assert all(label.startswith("api.") for label in labels)
    assert all(not label.startswith("api._") for label in labels)
    filtered = rt.suggestions("api.add_c")
    assert filtered[0]["label"] == "api.add_column("
    assert all("add_c" in item["label"] for item in filtered)


def test_suggestions_variables_and_general_prefix():
    rt = make_runtime()
    rt.locals["answer"] = 42
    rt.locals["apple"] = 1
    result = rt.suggestions("ans")
    assert [item["label"] for item in result] == ["answer"]
    assert result[0]["kind"] == "variable"
    api_var = rt.suggestions("ap", limit=100)
    assert api_var[0] == {"label": "api", "kind": "variable"}
    empty_prefix = rt.suggestions("", limit=4)
    assert len(empty_prefix) == 4
    assert all(set(item) == {"label", "kind"} for item in empty_prefix)
    assert rt.suggestions("zzz") == []
    assert rt.suggestions("api.", limit=0) == []


def test_complete_replaces_trailing_token():
    rt = make_runtime()
    rt.locals["answer"] = 42
    assert rt.complete("api.add_col") == "api.add_column("
    assert rt.complete("x = api.add_col") == "x = api.add_column("
    assert rt.complete("api.") == rt.suggestions("api.", limit=1)[0]["label"]
    assert rt.complete("ans") == "answer"
    assert rt.complete("x = ans") == "x = answer"
    assert rt.complete("zzz") is None
    assert rt.complete("print(") is None
    assert rt.complete("") is None or rt.complete("") in {
        item["label"] for item in rt.suggestions("", limit=1)
    }


def test_history_navigation_and_draft_reset():
    rt = make_runtime()
    assert rt.history_prev() is None
    assert rt.history_next() is None
    rt.execute("1 + 1")
    rt.execute("2 + 2")
    assert rt.history == ["1 + 1", "2 + 2"]
    assert rt.history_prev("draft") == "2 + 2"
    assert rt.history_prev("ignored") == "1 + 1"
    assert rt.history_prev("ignored") is None
    assert rt.history_next() == "2 + 2"
    assert rt.history_next() == "draft"
    assert rt.history_next() is None
    # New execution resets navigation index.
    assert rt.history_prev("x") == "2 + 2"
    rt.execute("3 + 3")
    assert rt.history_prev() == "3 + 3"
    assert rt.history == ["1 + 1", "2 + 2", "3 + 3"]


def test_history_next_returns_none_when_draft_empty():
    rt = make_runtime()
    rt.execute("x = 1")
    assert rt.history_prev("") == "x = 1"
    assert rt.history_next() is None


def test_transcript_is_bounded():
    rt = make_runtime()
    rt.write("\n".join(f"line {i}" for i in range(MAX_TRANSCRIPT_LINES + 50)))
    assert len(rt.output) == MAX_TRANSCRIPT_LINES
    assert rt.output[-1] == f"line {MAX_TRANSCRIPT_LINES + 49}"
