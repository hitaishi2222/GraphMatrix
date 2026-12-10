"""Curve digitizer tests (M9)."""

from __future__ import annotations

import numpy as np
import pytest

from graphmatrix.core.analysis.digitize import digitize_curve


def _line_image(slope_px: float = -0.8, thickness: int = 2) -> np.ndarray:
    """A black line on white: ``row = 180 - slope*(col-10)*`` over ``col`` in 10..190."""
    height = width = 200
    image = np.ones((height, width, 3), dtype=float)
    for col in range(10, 191):
        row = round(180 + slope_px * (col - 10))
        for offset in range(thickness):
            if 0 <= row + offset < height:
                image[row + offset, col] = 0.0
    return image


def test_recovers_known_slope():
    image = _line_image()
    result = digitize_curve(
        image,
        x_anchors=((10.0, 0.0), (190.0, 9.0)),
        y_anchors=((180.0, 0.0), (20.0, 8.0)),
    )
    x, y = result.curves["Digitized"]
    assert x.size == 181
    slope, _ = np.polyfit(x, y, 1)
    # 0.8 in data units: x spans 9 over 180 px, y spans 8 over 160 px.
    assert slope == pytest.approx(0.8, abs=0.02)
    assert result.summary["N points"] == 181


def test_color_isolation_picks_the_trace():
    rng = np.random.default_rng(0)
    image = rng.uniform(0.0, 0.4, size=(120, 160, 3))
    image[..., 2] += 0.4  # bluish background
    image = np.clip(image, 0, 1)
    for col in range(20, 140):
        row = round(100 - 0.5 * (col - 20))
        image[row, col] = (1.0, 0.0, 0.0)
    result = digitize_curve(
        image,
        x_anchors=((20.0, 0.0), (140.0, 12.0)),
        y_anchors=((100.0, 0.0), (40.0, 6.0)),
        color=(1.0, 0.0, 0.0),
        tolerance=0.2,
    )
    x, y = result.curves["Digitized"]
    assert x.size == 120
    slope, _ = np.polyfit(x, y, 1)
    assert slope == pytest.approx(0.5, abs=0.02)


def test_x_region_restriction():
    image = _line_image()
    result = digitize_curve(
        image,
        x_anchors=((10.0, 0.0), (190.0, 9.0)),
        y_anchors=((180.0, 0.0), (20.0, 8.0)),
        x_start=2.0,
        x_end=4.0,
    )
    x, _ = result.curves["Digitized"]
    assert x.min() >= 2.0
    assert x.max() <= 4.0


def test_bad_anchor_raises():
    image = _line_image()
    with pytest.raises(ValueError):
        digitize_curve(
            image,
            x_anchors=((10.0, 0.0), (10.0, 9.0)),
            y_anchors=((180.0, 0.0), (20.0, 8.0)),
        )


def test_degenerate_value_anchor_raises_for_both_axes():
    image = _line_image()
    with pytest.raises(ValueError, match="share the same value"):
        digitize_curve(
            image,
            x_anchors=((10.0, 0.0), (190.0, 9.0)),
            y_anchors=((180.0, 0.5), (20.0, 0.5)),
        )
    with pytest.raises(ValueError, match="share the same value"):
        digitize_curve(
            image,
            x_anchors=((10.0, 1.0), (190.0, 1.0)),
            y_anchors=((180.0, 0.0), (20.0, 8.0)),
        )


def test_degenerate_pixel_raises_even_without_ink():
    # Up-front validation: this must not collapse into the empty-result error.
    image = np.ones((100, 12, 3))
    image[30, :] = 0.0
    with pytest.raises(ValueError, match="share the same pixel coordinate"):
        digitize_curve(
            image,
            x_anchors=((0.0, 0.0), (11.0, 1.0)),
            y_anchors=((90.0, 0.0), (90.0, 1.0)),
        )


def test_no_ink_inside_span_raises_with_span_and_threshold():
    image = np.ones((100, 12, 3))
    image[30, :] = 0.0
    with pytest.raises(ValueError) as caught:
        digitize_curve(
            image,
            x_anchors=((0.0, 0.0), (11.0, 1.0)),
            y_anchors=((90.0, 0.0), (60.0, 1.0)),
        )
    message = str(caught.value)
    assert "rows 60" in message and "cols 0" in message
    assert "threshold=0.5" in message
    assert "outside the anchor span" in message


def test_no_ink_with_color_names_the_color():
    image = np.ones((100, 12, 3))
    with pytest.raises(ValueError, match="color="):
        digitize_curve(
            image,
            x_anchors=((0.0, 0.0), (11.0, 1.0)),
            y_anchors=((90.0, 0.0), (10.0, 1.0)),
            color=(1.0, 0.0, 0.0),
            tolerance=0.05,
        )


def test_log_y_axis_recovers_data_units():
    expected_y = 10 ** (-2 + np.linspace(0, 9, 181) / 9 * 4)  # 0.01 .. 100
    image = np.ones((200, 200, 3))
    for col in range(10, 191):
        row = round(190 - (np.log10(expected_y[col - 10]) + 2) / 4 * 180)
        image[row, col] = 0.0
    result = digitize_curve(
        image,
        x_anchors=((10.0, 0.0), (190.0, 9.0)),
        y_anchors=((190.0, 0.01), (10.0, 100.0)),
        y_scale="log",
    )
    _, y = result.curves["Digitized"]
    assert y[0] == pytest.approx(0.01)
    assert y[-1] == pytest.approx(100.0)
    assert np.allclose(np.log10(y), np.log10(expected_y), atol=0.02)


def test_log_x_axis_bounds_are_in_data_units():
    image = _line_image()
    result = digitize_curve(
        image,
        x_anchors=((10.0, 1.0), (190.0, 1000.0)),
        y_anchors=((180.0, 0.0), (20.0, 8.0)),
        x_scale="log",
        x_start=10.0,
        x_end=100.0,
    )
    x, _ = result.curves["Digitized"]
    assert x.min() >= 10.0
    assert x.max() <= 100.0


def test_log_scale_rejects_non_positive_anchors_and_bad_scale():
    image = _line_image()
    with pytest.raises(ValueError, match="positive anchor values"):
        digitize_curve(
            image,
            x_anchors=((10.0, 0.0), (190.0, 9.0)),
            y_anchors=((180.0, 0.0), (20.0, 8.0)),
            y_scale="log",
        )
    with pytest.raises(ValueError, match="y_scale must be"):
        digitize_curve(
            image,
            x_anchors=((10.0, 0.0), (190.0, 9.0)),
            y_anchors=((180.0, 0.0), (20.0, 8.0)),
            y_scale="sqrt",
        )


def test_hex_color_isolation():
    image = _line_image()
    result = digitize_curve(
        image,
        x_anchors=((10.0, 0.0), (190.0, 9.0)),
        y_anchors=((180.0, 0.0), (20.0, 8.0)),
        color="#000000",
        tolerance=0.2,
    )
    assert result.summary["N points"] == 181


def _png_line(tmp_path):
    from PIL import Image

    path = tmp_path / "plot.png"
    Image.fromarray((_line_image() * 255).astype("uint8")).save(path)
    return path


def test_digitize_into_project_adds_columns_and_plot(tmp_path):
    from graphmatrix.core.commands import CommandStack
    from graphmatrix.core.model import Project
    from graphmatrix.core.scripting.graphs import create_graph, digitize_into_project

    project = Project("T")
    commands = CommandStack()
    create_graph(project, commands, name="G")
    result = digitize_into_project(
        project,
        commands,
        image_path=str(_png_line(tmp_path)),
        x_anchors=[[10, 0], [190, 9]],
        y_anchors=[[180, 0], [20, 8]],
        graph="G",
    )
    assert result["summary"]["N points"] == 181
    assert result["points"]["x"][0] == 0.0
    sheet = project.workbooks[0].sheets[0]
    assert sheet.column_names == ["X", "Digitized"]
    assert project.graphs[0].layers[0].plots[0].y == "Digitized"
    assert project.graphs[0].layers[0].plots[0].style == "line"  # no symbol beads


def test_digitize_unknown_graph_adds_nothing(tmp_path):
    from graphmatrix.core.commands import CommandStack
    from graphmatrix.core.model import Project
    from graphmatrix.core.scripting.graphs import GraphToolError, digitize_into_project

    project = Project("T")
    with pytest.raises(GraphToolError, match="no graph named"):
        digitize_into_project(
            project,
            CommandStack(),
            image_path=str(_png_line(tmp_path)),
            x_anchors=[[10, 0], [190, 9]],
            y_anchors=[[180, 0], [20, 8]],
            graph="Nope",
        )
    assert project.workbooks == []  # atomic: no columns left behind


def test_digitize_recipe_and_pipeline(tmp_path):
    import yaml

    from graphmatrix.core.pipelines import run_pipeline
    from graphmatrix.core.recipes import Recipe, run_recipe

    path = _png_line(tmp_path)
    result = run_recipe(
        Recipe(
            "digitize",
            {
                "image_path": str(path),
                "x_anchors": [[10, 0], [190, 9]],
                "y_anchors": [[180, 0], [20, 8]],
            },
        ),
        None,
        [],
    )
    assert result.kind == "digitize"
    assert result.summary["N points"] == 181

    pipe = tmp_path / "pipe.yaml"
    pipe.write_text(
        yaml.safe_dump(
            {
                "name": "P",
                "steps": [
                    {
                        "digitize": {
                            "image": str(path),
                            "x_anchors": [[10, 0], [190, 9]],
                            "y_anchors": [[180, 0], [20, 8]],
                        }
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    project = run_pipeline(pipe)
    assert project.workbooks[0].sheets[0].column_names == ["X", "Digitized"]


def test_mcp_session_and_live_digitize(tmp_path, monkeypatch):
    from graphmatrix import mcp_server

    assert callable(mcp_server.digitize)
    assert callable(mcp_server.live_digitize)
    session = mcp_server.connect()
    result = mcp_server.digitize(
        session["project_id"],
        str(_png_line(tmp_path)),
        [[10, 0], [190, 9]],
        [[180, 0], [20, 8]],
    )
    assert result["summary"]["N points"] == 181

    seen: dict = {}

    def fake_request(op, **payload):
        seen.update(payload)
        return {
            "ok": True,
            "stdout": mcp_server._JSON_MARKER + '{"summary": {"N points": 181.0}}',
        }

    monkeypatch.setattr("graphmatrix.core.ipc.request", fake_request)
    live = mcp_server.live_digitize(
        "plot.png", [[10, 0], [190, 9]], [[180, 0], [20, 8]], graph="G"
    )
    assert live["summary"]["N points"] == 181
    assert "digitize_into_project" in seen["code"]
    assert seen["open_graphs"] is True
