//! Publication-paper figure scene: pure layout geometry, GPUI painting and
//! hit-testing helpers used by the Figure workspace.

pub mod layout;
pub mod marker;
pub mod marks;
pub mod math;
pub mod svg;
pub mod view;

pub use layout::{
    DEFAULT_AXIS_LABEL_GAP, FigureLayout, FigureStyle, LINE_STYLE_OPTIONS, PAPER_H, PAPER_W,
    PLOT_H, PLOT_W, PLOT_X, PLOT_Y, Rect, axis_label_gap, figure_font_name, figure_style,
    line_style_dashes, line_style_label, map_data, nearest_point, paper_size, sample_series,
    set_axis_label_gap, unmap_data, view_figure,
};
pub use marker::{MARKER_TOKENS, MarkerShape, marker_shape, marker_token, next_marker_token};
pub use math::{render_math, render_tick_label};
pub use svg::{SvgOptions, figure_svg};
pub use view::{
    FigureRenderOptions, paint_marker_at, paint_marker_in_bounds, render_paper,
    workspace_grid_canvas,
};
