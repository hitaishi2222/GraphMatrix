"""Headless tests for the pure-Python chart interaction helpers."""

from __future__ import annotations

import json
import math

import pytest

from graphmatrix.gpui.chart_ux import (
    DataView,
    DrawingShape,
    ScaleMode,
    ShapeKind,
    axis_badge_rect,
    crosshair_guides,
    format_ux_number,
    m4_indices,
    margin_range,
    visible_autoscale,
)
from graphmatrix.gpui.geometry import Rect

# -- number / scale formatting ----------------------------------------------


def test_format_ux_number_compacts_and_avoids_negative_zero():
    assert format_ux_number(0.0) == "0"
    assert format_ux_number(-0.0) == "0"
    assert format_ux_number(1.2300) == "1.23"
    assert format_ux_number(100) == "100"
    assert format_ux_number(12345.678, digits=2) == "12345.68"
    assert format_ux_number(12.3456, digits=2, signed=True) == "+12.35"
    assert format_ux_number(-12.3456, digits=2, signed=True) == "-12.35"
    assert format_ux_number(100000) == "1e+5"
    assert format_ux_number(0.0000123) == "1.23e-5"
    assert format_ux_number(float("nan")) == ""
    assert format_ux_number(float("inf")) == ""


def test_scale_mode_transform_inverse_and_labels():
    assert ScaleMode.LINEAR.transform(2.5) == 2.5
    assert ScaleMode.LINEAR.inverse(2.5) == 2.5
    assert ScaleMode.LINEAR.label(2.5) == "2.5"

    assert ScaleMode.LOG.is_log and not ScaleMode.LINEAR.is_log
    assert ScaleMode.LOG.transform(1000.0) == pytest.approx(3.0)
    assert ScaleMode.LOG.inverse(3.0) == pytest.approx(1000.0)
    assert math.isnan(ScaleMode.LOG.transform(0.0))
    assert math.isnan(ScaleMode.LOG.transform(-2.0))
    assert ScaleMode.LOG.label(100.0) == "100"
    assert ScaleMode.LOG.label(0.0) == ""

    percent = ScaleMode.PERCENT
    assert percent.is_relative
    assert percent.transform(110.0, reference=100.0) == pytest.approx(10.0)
    assert percent.transform(90.0, reference=100.0) == pytest.approx(-10.0)
    assert percent.inverse(10.0, reference=100.0) == pytest.approx(110.0)
    assert percent.inverse(-10.0, reference=100.0) == pytest.approx(90.0)
    assert percent.label(110.0, reference=100.0) == "+10%"
    assert percent.label(90.0, reference=100.0) == "-10%"
    assert percent.label(100.0, reference=100.0) == "0%"
    assert math.isnan(percent.transform(10.0, reference=0.0))
    assert percent.label(10.0, reference=0.0) == ""

    indexed = ScaleMode.INDEXED
    assert indexed.is_relative
    assert indexed.transform(250.0, reference=200.0) == pytest.approx(125.0)
    assert indexed.inverse(125.0, reference=200.0) == pytest.approx(250.0)
    assert indexed.label(250.0, reference=200.0) == "125"
    assert indexed.label(200.0, reference=200.0) == "100"
    assert math.isnan(indexed.inverse(10.0, reference=float("nan")))
    assert percent.label(float("nan"), reference=100.0) == ""


# -- crosshair guides and axis badges ----------------------------------------


def test_crosshair_guides_clip_snap_and_hide_outside():
    plot = Rect(10, 20, 100, 50)
    guides = crosshair_guides(50, 40, plot)
    assert guides.visible
    assert (guides.x, guides.y) == (50.0, 40.0)
    assert guides.vertical is not None
    assert guides.horizontal is not None
    assert guides.vertical.start == (50.0, 20.0)
    assert guides.vertical.end == (50.0, 70.0)
    assert guides.horizontal.start == (10.0, 40.0)
    assert guides.horizontal.end == (110.0, 40.0)

    snapped = crosshair_guides(50, 40, plot, snap_x=150, snap_y=-5)
    assert snapped.visible
    assert snapped.x == 110.0 and snapped.y == 20.0
    assert snapped.vertical.start == (110.0, 20.0)

    fallback = crosshair_guides(50, 40, plot, snap_x=float("nan"), snap_y=25)
    assert (fallback.x, fallback.y) == (50.0, 25.0)

    outside = crosshair_guides(5, 40, plot)
    assert not outside.visible
    assert outside.vertical is None and outside.horizontal is None
    edge = crosshair_guides(10, 70, plot)
    assert edge.visible
    invalid = crosshair_guides(float("nan"), 40, plot)
    assert not invalid.visible


def test_axis_badge_rect_positions_and_clamps():
    plot = Rect(100, 50, 200, 100)
    size = (60.0, 18.0)
    assert axis_badge_rect("x", (200, 0), plot, size) == Rect(170.0, 154.0, 60, 18)
    assert axis_badge_rect("x", (105, 0), plot, size) == Rect(100.0, 154.0, 60, 18)
    assert axis_badge_rect("x", (295, 0), plot, size) == Rect(240.0, 154.0, 60, 18)
    assert axis_badge_rect("x", (200, 0), plot, (250, 18)) == Rect(
        100.0, 154.0, 250, 18
    )
    assert axis_badge_rect("y", (0, 100), plot, size) == Rect(36.0, 91.0, 60, 18)
    assert axis_badge_rect("y", (0, 51), plot, size) == Rect(36.0, 50.0, 60, 18)
    assert axis_badge_rect("y", (0, 149), plot, size) == Rect(36.0, 132.0, 60, 18)
    assert axis_badge_rect("y2", (0, 100), plot, size) == Rect(304.0, 91.0, 60, 18)
    with pytest.raises(ValueError):
        axis_badge_rect("z", (0, 0), plot, size)


# -- data/view coordinates and drawing shapes --------------------------------


def _view() -> DataView:
    return DataView(
        plot_rect=Rect(100, 50, 200, 100),
        x_domain=(0.0, 10.0),
        y_domain=(0.0, 100.0),
    )


def test_data_view_roundtrip_linear_and_log():
    view = _view()
    assert view.to_view(5.0, 50.0) == (200.0, 100.0)
    assert view.to_view(4.0, 80.0) == (180.0, 70.0)
    assert view.to_data(180.0, 70.0) == pytest.approx((4.0, 80.0))
    assert view.to_data(100.0, 150.0) == pytest.approx((0.0, 0.0))
    assert view.to_data(300.0, 50.0) == pytest.approx((10.0, 100.0))

    log_view = DataView(
        plot_rect=Rect(0, 0, 100, 100),
        x_domain=(1.0, 100.0),
        y_domain=(1.0, 1000.0),
        x_log=True,
        y_log=True,
    )
    px, py = log_view.to_view(10.0, 100.0)
    assert (px, py) == pytest.approx((50.0, 100.0 / 3.0))
    assert log_view.to_data(px, py) == pytest.approx((10.0, 100.0))
    assert math.isnan(log_view.to_view(0.0, 10.0)[0])


def test_drawing_shape_serialization_roundtrip_and_validation():
    shape = DrawingShape(
        "s1",
        ShapeKind.RECTANGLE,
        1.5,
        2.5,
        x2=4.5,
        y2=6.5,
        text="box",
        font_size=13.0,
        color="#ff0000",
        fill="#11223344",
        line_width=2.0,
        visible=True,
        locked=True,
    )
    data = shape.to_dict()
    assert data == {
        "id": "s1",
        "kind": "rectangle",
        "x1": 1.5,
        "y1": 2.5,
        "x2": 4.5,
        "y2": 6.5,
        "text": "box",
        "font_size": 13.0,
        "color": "#ff0000",
        "fill": "#11223344",
        "line_width": 2.0,
        "visible": True,
        "locked": True,
    }
    assert json.loads(shape.to_json()) == data
    assert DrawingShape.from_json(shape.to_json()) == shape
    assert DrawingShape.from_dict(data) == shape

    hline = DrawingShape("h", "hline", 0.0, 5.0)
    assert hline.kind is ShapeKind.HLINE
    assert hline.x2 == 0.0 and hline.y2 == 5.0
    roundtrip = DrawingShape.from_dict(
        {"id": "h", "kind": "hline", "x1": 0.0, "y1": 5.0}
    )
    assert roundtrip == hline

    with pytest.raises(ValueError):
        DrawingShape.from_json("{not json")
    with pytest.raises(ValueError):
        DrawingShape.from_json("[]")
    with pytest.raises(ValueError):
        DrawingShape.from_dict({"id": "x", "x1": 0, "y1": 0})
    with pytest.raises(ValueError):
        DrawingShape.from_dict({"kind": "text", "x1": 0, "y1": 0})
    with pytest.raises(ValueError):
        DrawingShape.from_dict(
            {"id": "x", "kind": "trendline", "x1": 0, "y1": 0, "x2": "nan"}
        )
    with pytest.raises(ValueError):
        DrawingShape.from_dict({"id": "x", "kind": "spiral", "x1": 0, "y1": 0})
    with pytest.raises(ValueError):
        DrawingShape("bad", ShapeKind.TEXT, float("nan"), 0.0, text="x")
    with pytest.raises(TypeError):
        DrawingShape.from_dict([])  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        DrawingShape("", ShapeKind.TEXT, 0.0, 0.0)
    with pytest.raises(ValueError):
        DrawingShape("t", ShapeKind.TEXT, 0.0, 0.0, font_size=0.0)
    with pytest.raises(ValueError):
        DrawingShape("t", ShapeKind.TEXT, 0.0, 0.0, line_width=-1.0)


def test_drawing_shape_handles_and_moves():
    view = _view()
    plot = view.plot_rect
    hline = DrawingShape("h", ShapeKind.HLINE, 0.0, 50.0)
    assert hline.handles(view) == {
        "start": (plot.x0, 100.0),
        "end": (plot.x1, 100.0),
    }
    vline = DrawingShape("v", ShapeKind.VLINE, 5.0, 0.0)
    assert vline.handles(view) == {
        "start": (200.0, plot.y0),
        "end": (200.0, plot.y1),
    }
    text = DrawingShape("t", ShapeKind.TEXT, 1.0, 10.0, text="hello")
    assert text.handles(view) == {"anchor": (120.0, 140.0)}
    trend = DrawingShape("l", ShapeKind.TRENDLINE, 1.0, 20.0, x2=9.0, y2=80.0)
    assert trend.handles(view) == {"p1": (120.0, 130.0), "p2": (280.0, 70.0)}
    rect = DrawingShape("r", ShapeKind.RECTANGLE, 1.0, 20.0, x2=9.0, y2=80.0)
    assert rect.handles(view) == {
        "p1": (120.0, 130.0),
        "p2": (280.0, 70.0),
        "p3": (280.0, 130.0),
        "p4": (120.0, 70.0),
    }

    moved = trend.move_data(1.0, -2.0)
    assert (moved.x1, moved.y1, moved.x2, moved.y2) == (2.0, 18.0, 10.0, 78.0)
    moved_h = hline.move_data(999.0, 3.0)
    assert (moved_h.x1, moved_h.y1, moved_h.y2) == (0.0, 53.0, 53.0)
    moved_v = vline.move_data(2.0, 999.0)
    assert (moved_v.x1, moved_v.x2, moved_v.y1) == (7.0, 7.0, 0.0)
    moved_t = text.move_data(2.0, 5.0)
    assert (moved_t.x1, moved_t.y1) == (3.0, 15.0)

    # 20px right, 10px up on a 200x100 plot over 10 x 100 data units.
    moved_view = trend.move_view(20.0, -10.0, view)
    assert (moved_view.x1, moved_view.y1) == pytest.approx((2.0, 30.0))
    assert (moved_view.x2, moved_view.y2) == pytest.approx((10.0, 90.0))

    log_view = DataView(
        plot_rect=Rect(0, 0, 100, 200),
        x_domain=(1.0, 100.0),
        y_domain=(1.0, 100.0),
        x_log=True,
        y_log=True,
    )
    log_hline = DrawingShape("lh", ShapeKind.HLINE, 1.0, 10.0)
    moved_log = log_hline.move_view(0.0, -40.0, log_view)
    assert log_view.to_view(moved_log.x1, moved_log.y1)[1] == pytest.approx(60.0)
    assert moved_log.y1 > 10.0


def test_drawing_shape_resize_handles_data_and_view():
    trend = DrawingShape("l", ShapeKind.TRENDLINE, 1.0, 20.0, x2=9.0, y2=80.0)
    resized = trend.with_handle_at("p1", 2.0, 30.0)
    assert (resized.x1, resized.y1, resized.x2, resized.y2) == (
        2.0,
        30.0,
        9.0,
        80.0,
    )
    resized = trend.with_handle_at("p2", 8.0, 70.0)
    assert (resized.x1, resized.y1, resized.x2, resized.y2) == (
        1.0,
        20.0,
        8.0,
        70.0,
    )
    with pytest.raises(ValueError):
        trend.with_handle_at("p3", 0.0, 0.0)

    rect = DrawingShape("r", ShapeKind.RECTANGLE, 1.0, 20.0, x2=9.0, y2=80.0)
    p3 = rect.with_handle_at("p3", 8.0, 25.0)
    assert (p3.x1, p3.y1, p3.x2, p3.y2) == (1.0, 25.0, 8.0, 80.0)
    p4 = rect.with_handle_at("p4", 2.0, 75.0)
    assert (p4.x1, p4.y1, p4.x2, p4.y2) == (2.0, 20.0, 9.0, 75.0)
    with pytest.raises(ValueError):
        rect.with_handle_at("nope", 0.0, 0.0)

    hline = DrawingShape("h", ShapeKind.HLINE, 4.0, 50.0)
    resized_h = hline.with_handle_at("end", 99.0, 60.0)
    assert (resized_h.x1, resized_h.y1, resized_h.y2) == (4.0, 60.0, 60.0)
    with pytest.raises(ValueError):
        hline.with_handle_at("p1", 0.0, 0.0)
    vline = DrawingShape("v", ShapeKind.VLINE, 5.0, 0.0)
    resized_v = vline.with_handle_at("start", 3.0, 99.0)
    assert (resized_v.x1, resized_v.x2, resized_v.y1) == (3.0, 3.0, 0.0)
    with pytest.raises(ValueError):
        vline.with_handle_at("anchor", 0.0, 0.0)
    text = DrawingShape("t", ShapeKind.TEXT, 1.0, 2.0, text="x")
    resized_t = text.with_handle_at("anchor", 4.0, 5.0)
    assert (resized_t.x1, resized_t.y1) == (4.0, 5.0)
    with pytest.raises(ValueError):
        text.with_handle_at("p1", 0.0, 0.0)

    view = _view()
    view_resized = trend.with_handle_at_view("p2", 200.0, 100.0, view)
    assert (view_resized.x2, view_resized.y2) == pytest.approx((5.0, 50.0))
    assert trend.with_handle_at_view("p1", float("nan"), 0.0, view) == trend


def test_drawing_shape_hit_testing():
    view = _view()
    trend = DrawingShape("l", ShapeKind.TRENDLINE, 1.0, 20.0, x2=9.0, y2=80.0)
    assert trend.hit_test(200.0, 100.0, view)
    assert trend.hit_test(120.0, 130.0, view)
    assert not trend.hit_test(110.0, 60.0, view)
    assert not trend.hit_test(float("nan"), 100.0, view)

    arrow = DrawingShape("a", ShapeKind.ARROW, 1.0, 20.0, x2=9.0, y2=80.0)
    assert arrow.hit_test(200.0, 100.0, view)
    ray = DrawingShape("ray", ShapeKind.RAY, 1.0, 20.0, x2=9.0, y2=80.0)
    assert ray.hit_test(200.0, 100.0, view)
    assert ray.hit_test(360.0, 40.0, view)
    assert not ray.hit_test(40.0, 160.0, view)

    hline = DrawingShape("h", ShapeKind.HLINE, 0.0, 50.0)
    assert hline.hit_test(200.0, 103.0, view)
    assert not hline.hit_test(200.0, 110.0, view)
    assert hline.hit_test(95.0, 100.0, view)
    assert not hline.hit_test(90.0, 100.0, view)
    vline = DrawingShape("v", ShapeKind.VLINE, 5.0, 0.0)
    assert vline.hit_test(203.0, 100.0, view)
    assert not vline.hit_test(210.0, 100.0, view)

    rect = DrawingShape("r", ShapeKind.RECTANGLE, 1.0, 20.0, x2=9.0, y2=80.0)
    assert rect.hit_test(200.0, 100.0, view)
    assert rect.hit_test(118.0, 100.0, view)
    assert not rect.hit_test(110.0, 100.0, view)

    ellipse = DrawingShape("e", ShapeKind.ELLIPSE, 1.0, 20.0, x2=9.0, y2=80.0)
    assert ellipse.hit_test(200.0, 100.0, view)
    assert ellipse.hit_test(120.0, 100.0, view)
    assert not ellipse.hit_test(115.0, 65.0, view)

    text = DrawingShape("t", ShapeKind.TEXT, 1.0, 10.0, text="hello", font_size=12.0)
    assert text.hit_test(125.0, 145.0, view)
    assert not text.hit_test(200.0, 100.0, view)

    hidden = DrawingShape("h2", ShapeKind.HLINE, 0.0, 50.0, visible=False)
    assert not hidden.hit_test(200.0, 100.0, view)
    locked = DrawingShape("h3", ShapeKind.HLINE, 0.0, 50.0, locked=True)
    assert not locked.hit_test(200.0, 100.0, view)


def test_drawing_shape_handle_hit_testing():
    view = _view()
    trend = DrawingShape("l", ShapeKind.TRENDLINE, 1.0, 20.0, x2=9.0, y2=80.0)
    assert trend.hit_test_handle(122.0, 131.0, view) == "p1"
    assert trend.hit_test_handle(278.0, 69.0, view) == "p2"
    assert trend.hit_test_handle(200.0, 100.0, view) is None
    assert trend.hit_test_handle(124.0, 133.0, view, tolerance=2.0) is None
    assert trend.hit_test_handle(float("nan"), 0.0, view) is None

    rect = DrawingShape("r", ShapeKind.RECTANGLE, 1.0, 20.0, x2=9.0, y2=80.0)
    assert rect.hit_test_handle(280.0, 130.0, view) == "p3"
    assert rect.hit_test_handle(120.0, 70.0, view) == "p4"

    hline = DrawingShape("h", ShapeKind.HLINE, 0.0, 50.0)
    assert hline.hit_test_handle(100.0, 101.0, view) == "start"
    assert hline.hit_test_handle(300.0, 101.0, view) == "end"
    vline = DrawingShape("v", ShapeKind.VLINE, 5.0, 0.0)
    assert vline.hit_test_handle(201.0, 50.0, view) == "start"
    text = DrawingShape("t", ShapeKind.TEXT, 1.0, 10.0, text="hello")
    assert text.hit_test_handle(119.0, 141.0, view) == "anchor"

    locked = DrawingShape("h2", ShapeKind.HLINE, 0.0, 50.0, locked=True)
    assert locked.hit_test_handle(100.0, 100.0, view) is None
    hidden = DrawingShape("h3", ShapeKind.HLINE, 0.0, 50.0, visible=False)
    assert hidden.hit_test_handle(100.0, 100.0, view) is None


# -- visible-range autoscale --------------------------------------------------


def test_margin_range_linear_log_and_edges():
    assert margin_range(0.0, 10.0, pad=0.1) == (-1.0, 11.0)
    assert margin_range(10.0, 0.0, pad=0.0) == (0.0, 10.0)
    assert margin_range(5.0, 5.0, pad=0.0) == (2.5, 7.5)
    assert margin_range(5.0, 5.0, pad=0.1) == (2.0, 8.0)
    assert margin_range(0.0, 0.0, pad=0.0) == (-0.5, 0.5)
    assert margin_range(10.0, 20.0, pad=0.05, include_zero=True) == (-1.0, 21.0)
    assert margin_range(0.0, 10.0, pad=-1.0) == (0.0, 10.0)
    assert margin_range(1.0, 100.0, pad=0.1, log=True) == pytest.approx(
        (10.0**-0.2, 10.0**2.2)
    )
    assert margin_range(10.0, 10.0, pad=0.0, log=True) == pytest.approx(
        (10.0 / 1.5, 15.0)
    )
    assert margin_range(
        1.0, 10.0, pad=0.1, log=True, include_zero=True
    ) == pytest.approx((10.0**-0.1, 10.0**1.1))
    with pytest.raises(ValueError):
        margin_range(0.0, 10.0, log=True)
    with pytest.raises(ValueError):
        margin_range(float("nan"), 10.0)
    with pytest.raises(ValueError):
        margin_range(0.0, 10.0, pad=float("inf"))


def test_visible_autoscale_visible_window_fixed_and_log():
    x_values = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0]
    y_values = [10.0, 1000.0, -500.0, 20.0, 30.0, 40.0]
    assert visible_autoscale(x_values, y_values, (1.0, 3.0), pad=0.05) == pytest.approx(
        (-575.0, 1075.0)
    )
    assert visible_autoscale(x_values, y_values, None, pad=0.0) == (
        -500.0,
        1000.0,
    )

    unsorted = visible_autoscale(
        [2.0, 0.0, 3.0, 1.0],
        [-500.0, 10.0, 20.0, 1000.0],
        (1.0, 3.0),
        pad=0.05,
    )
    assert unsorted == pytest.approx((-575.0, 1075.0))

    dirty = visible_autoscale(
        [0.0, 1.0, 2.0, 3.0, 4.0],
        [float("nan"), 5.0, float("inf"), 15.0, 25.0],
        (0.0, 4.0),
        pad=0.0,
    )
    assert dirty == (5.0, 25.0)

    log_range = visible_autoscale(
        [0.0, 1.0, 2.0, 3.0, 4.0],
        [-1.0, 0.0, 10.0, 100.0, float("nan")],
        (0.0, 4.0),
        log=True,
        pad=0.05,
    )
    assert log_range == pytest.approx((10.0**0.95, 10.0**2.05))

    assert visible_autoscale(
        [0.0, 1.0], [10.0, 20.0], (5.0, 6.0), pad=0.1, fallback=(2.0, 4.0)
    ) == pytest.approx((1.8, 4.2))
    log_fallback = visible_autoscale(
        [0.0], [10.0], (5.0, 6.0), log=True, pad=0.05, fallback=(0.0, 1.0)
    )
    assert log_fallback == pytest.approx((10.0**-0.05, 10.0**1.05))

    assert visible_autoscale(
        [0.0, 1.0],
        [10.0, 20.0],
        (0.0, 1.0),
        pad=0.0,
        include_zero=True,
    ) == (0.0, 20.0)
    assert visible_autoscale(
        [0.0, 1.0], [10.0, 20.0], (0.0, 1.0), pad=0.1, fixed=(0.0, None)
    ) == pytest.approx((0.0, 21.0))
    assert visible_autoscale(
        [0.0, 1.0], [10.0, 20.0], (0.0, 1.0), fixed=(1.0, 9.0)
    ) == (1.0, 9.0)
    assert visible_autoscale(
        [0.0, 1.0], [10.0, 20.0], (0.0, 1.0), fixed=(100.0, None)
    ) == pytest.approx((100.0, 105.0))

    with pytest.raises(ValueError):
        visible_autoscale([0.0], [1.0], fixed=(9.0, 1.0))
    with pytest.raises(ValueError):
        visible_autoscale([0.0], [1.0], log=True, fixed=(0.0, None))
    with pytest.raises(ValueError):
        visible_autoscale([0.0], [1.0], (float("nan"), 1.0))


# -- M4 min/max decimation ----------------------------------------------------


def test_m4_indices_preserves_extrema_in_range_and_handles_unsorted():
    x_values = list(range(1000))
    y_values = [0.0] * 1000
    y_values[123] = 100.0
    y_values[124] = -100.0
    y_values[250] = 50.0
    indices = m4_indices(x_values, y_values, columns=50)
    assert indices == sorted(set(indices))
    assert len(indices) <= 200
    assert 0 in indices and 999 in indices
    assert 123 in indices and 124 in indices
    assert 250 in indices

    ranged = m4_indices(x_values, y_values, (200, 500), columns=20)
    assert ranged
    assert all(200 <= index <= 500 for index in ranged)
    assert 250 in ranged
    assert 0 not in ranged and 999 not in ranged
    assert len(ranged) <= 80

    reversed_range = m4_indices(x_values, y_values, (8, 2), columns=10)
    assert reversed_range
    assert all(2 <= index <= 8 for index in reversed_range)

    assert m4_indices([2.0, 0.0, 1.0], [20.0, 0.0, 10.0], columns=1) == [
        0,
        1,
        2,
    ]
    assert m4_indices([2.0, 0.0, 1.0], [20.0, float("nan"), 10.0], columns=1) == [0, 2]
    assert m4_indices([2.0, 0.0, 1.0], [20.0, 5.0, 10.0], (0.0, 1.0), columns=1) == [
        1,
        2,
    ]

    assert m4_indices([5.0, 5.0, 5.0], [1.0, 2.0, 3.0], columns=10) == [
        0,
        1,
        2,
    ]
    assert m4_indices([0.0, 1.0, 2.0], [1.0, float("nan"), 3.0], columns=10) == [0, 2]
    assert m4_indices([0.0, float("nan"), 2.0], [1.0, 2.0, 3.0], columns=10) == [
        0,
        2,
    ]
    assert m4_indices([0.0, 1.0, 2.0], [float("nan")] * 3, columns=10) == []
    assert m4_indices([], [], columns=10) == []
    assert m4_indices([0.0, 1.0], [0.0, 1.0], columns=0) == []
    assert m4_indices([0.0, 1.0], [0.0, 1.0], (float("nan"), 1.0)) == []
