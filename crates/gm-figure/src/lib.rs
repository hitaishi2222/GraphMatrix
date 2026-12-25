//! Publication-paper figure scene: pure layout geometry, GPUI painting and
//! hit-testing helpers used by the Figure workspace.

pub mod layout;
pub mod view;

pub use layout::{
    FigureLayout, PAPER_H, PAPER_W, PLOT_H, PLOT_W, PLOT_X, PLOT_Y, Rect, map_data, nearest_point,
    sample_series, unmap_data, view_figure,
};
pub use view::{FigureRenderOptions, render_paper, workspace_grid_canvas};
