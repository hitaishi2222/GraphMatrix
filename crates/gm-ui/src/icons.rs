//! Embedded Lucide icon set (ISC) used by the shell.

use std::borrow::Cow;

pub const ICONS: &[(&str, &[u8])] = &[
    (
        "activity.svg",
        include_bytes!("../../../assets/icons/activity.svg"),
    ),
    (
        "arrow-left.svg",
        include_bytes!("../../../assets/icons/arrow-left.svg"),
    ),
    (
        "arrow-right.svg",
        include_bytes!("../../../assets/icons/arrow-right.svg"),
    ),
    (
        "arrow-up-right.svg",
        include_bytes!("../../../assets/icons/arrow-up-right.svg"),
    ),
    (
        "book-open.svg",
        include_bytes!("../../../assets/icons/book-open.svg"),
    ),
    (
        "bookmark.svg",
        include_bytes!("../../../assets/icons/bookmark.svg"),
    ),
    (
        "braces.svg",
        include_bytes!("../../../assets/icons/braces.svg"),
    ),
    (
        "chart-column.svg",
        include_bytes!("../../../assets/icons/chart-column.svg"),
    ),
    (
        "chart-line.svg",
        include_bytes!("../../../assets/icons/chart-line.svg"),
    ),
    (
        "chart-scatter.svg",
        include_bytes!("../../../assets/icons/chart-scatter.svg"),
    ),
    (
        "chart-spline.svg",
        include_bytes!("../../../assets/icons/chart-spline.svg"),
    ),
    (
        "check.svg",
        include_bytes!("../../../assets/icons/check.svg"),
    ),
    (
        "chevron-down.svg",
        include_bytes!("../../../assets/icons/chevron-down.svg"),
    ),
    (
        "chevron-right.svg",
        include_bytes!("../../../assets/icons/chevron-right.svg"),
    ),
    (
        "chevrons-up-down.svg",
        include_bytes!("../../../assets/icons/chevrons-up-down.svg"),
    ),
    (
        "circle-dot.svg",
        include_bytes!("../../../assets/icons/circle-dot.svg"),
    ),
    (
        "circle-help.svg",
        include_bytes!("../../../assets/icons/circle-help.svg"),
    ),
    (
        "circle-play.svg",
        include_bytes!("../../../assets/icons/circle-play.svg"),
    ),
    (
        "clipboard-list.svg",
        include_bytes!("../../../assets/icons/clipboard-list.svg"),
    ),
    (
        "clock.svg",
        include_bytes!("../../../assets/icons/clock.svg"),
    ),
    (
        "columns-3.svg",
        include_bytes!("../../../assets/icons/columns-3.svg"),
    ),
    (
        "command.svg",
        include_bytes!("../../../assets/icons/command.svg"),
    ),
    ("copy.svg", include_bytes!("../../../assets/icons/copy.svg")),
    (
        "corner-down-right.svg",
        include_bytes!("../../../assets/icons/corner-down-right.svg"),
    ),
    (
        "crosshair.svg",
        include_bytes!("../../../assets/icons/crosshair.svg"),
    ),
    (
        "database.svg",
        include_bytes!("../../../assets/icons/database.svg"),
    ),
    (
        "download.svg",
        include_bytes!("../../../assets/icons/download.svg"),
    ),
    (
        "ellipsis.svg",
        include_bytes!("../../../assets/icons/ellipsis.svg"),
    ),
    (
        "eraser.svg",
        include_bytes!("../../../assets/icons/eraser.svg"),
    ),
    ("eye.svg", include_bytes!("../../../assets/icons/eye.svg")),
    (
        "file-code.svg",
        include_bytes!("../../../assets/icons/file-code.svg"),
    ),
    (
        "filter.svg",
        include_bytes!("../../../assets/icons/filter.svg"),
    ),
    (
        "flask-conical.svg",
        include_bytes!("../../../assets/icons/flask-conical.svg"),
    ),
    (
        "folder-open.svg",
        include_bytes!("../../../assets/icons/folder-open.svg"),
    ),
    (
        "folder-plus.svg",
        include_bytes!("../../../assets/icons/folder-plus.svg"),
    ),
    (
        "folder-tree.svg",
        include_bytes!("../../../assets/icons/folder-tree.svg"),
    ),
    (
        "folder.svg",
        include_bytes!("../../../assets/icons/folder.svg"),
    ),
    (
        "function-square.svg",
        include_bytes!("../../../assets/icons/function-square.svg"),
    ),
    (
        "git-branch.svg",
        include_bytes!("../../../assets/icons/git-branch.svg"),
    ),
    (
        "grid-3x3.svg",
        include_bytes!("../../../assets/icons/grid-3x3.svg"),
    ),
    ("hand.svg", include_bytes!("../../../assets/icons/hand.svg")),
    ("hash.svg", include_bytes!("../../../assets/icons/hash.svg")),
    (
        "history.svg",
        include_bytes!("../../../assets/icons/history.svg"),
    ),
    ("info.svg", include_bytes!("../../../assets/icons/info.svg")),
    (
        "layers.svg",
        include_bytes!("../../../assets/icons/layers.svg"),
    ),
    (
        "layout-grid.svg",
        include_bytes!("../../../assets/icons/layout-grid.svg"),
    ),
    (
        "list-restart.svg",
        include_bytes!("../../../assets/icons/list-restart.svg"),
    ),
    (
        "maximize.svg",
        include_bytes!("../../../assets/icons/maximize.svg"),
    ),
    (
        "minus.svg",
        include_bytes!("../../../assets/icons/minus.svg"),
    ),
    (
        "more-horizontal.svg",
        include_bytes!("../../../assets/icons/more-horizontal.svg"),
    ),
    (
        "mouse-pointer-2.svg",
        include_bytes!("../../../assets/icons/mouse-pointer-2.svg"),
    ),
    (
        "move-vertical.svg",
        include_bytes!("../../../assets/icons/move-vertical.svg"),
    ),
    ("move.svg", include_bytes!("../../../assets/icons/move.svg")),
    (
        "paint-bucket.svg",
        include_bytes!("../../../assets/icons/paint-bucket.svg"),
    ),
    (
        "palette.svg",
        include_bytes!("../../../assets/icons/palette.svg"),
    ),
    (
        "panel-right-close.svg",
        include_bytes!("../../../assets/icons/panel-right-close.svg"),
    ),
    (
        "panel-right-open.svg",
        include_bytes!("../../../assets/icons/panel-right-open.svg"),
    ),
    (
        "pause.svg",
        include_bytes!("../../../assets/icons/pause.svg"),
    ),
    (
        "pen-line.svg",
        include_bytes!("../../../assets/icons/pen-line.svg"),
    ),
    (
        "pipette.svg",
        include_bytes!("../../../assets/icons/pipette.svg"),
    ),
    ("play.svg", include_bytes!("../../../assets/icons/play.svg")),
    ("plus.svg", include_bytes!("../../../assets/icons/plus.svg")),
    (
        "redo-2.svg",
        include_bytes!("../../../assets/icons/redo-2.svg"),
    ),
    (
        "rotate-ccw.svg",
        include_bytes!("../../../assets/icons/rotate-ccw.svg"),
    ),
    (
        "rows-3.svg",
        include_bytes!("../../../assets/icons/rows-3.svg"),
    ),
    ("save.svg", include_bytes!("../../../assets/icons/save.svg")),
    (
        "scan-line.svg",
        include_bytes!("../../../assets/icons/scan-line.svg"),
    ),
    (
        "search.svg",
        include_bytes!("../../../assets/icons/search.svg"),
    ),
    (
        "sigma.svg",
        include_bytes!("../../../assets/icons/sigma.svg"),
    ),
    (
        "sliders-horizontal.svg",
        include_bytes!("../../../assets/icons/sliders-horizontal.svg"),
    ),
    (
        "sparkles.svg",
        include_bytes!("../../../assets/icons/sparkles.svg"),
    ),
    (
        "split.svg",
        include_bytes!("../../../assets/icons/split.svg"),
    ),
    (
        "square-function.svg",
        include_bytes!("../../../assets/icons/square-function.svg"),
    ),
    (
        "square-pen.svg",
        include_bytes!("../../../assets/icons/square-pen.svg"),
    ),
    (
        "square-terminal.svg",
        include_bytes!("../../../assets/icons/square-terminal.svg"),
    ),
    (
        "square.svg",
        include_bytes!("../../../assets/icons/square.svg"),
    ),
    (
        "table-2.svg",
        include_bytes!("../../../assets/icons/table-2.svg"),
    ),
    (
        "target.svg",
        include_bytes!("../../../assets/icons/target.svg"),
    ),
    (
        "trash-2.svg",
        include_bytes!("../../../assets/icons/trash-2.svg"),
    ),
    ("type.svg", include_bytes!("../../../assets/icons/type.svg")),
    (
        "undo-2.svg",
        include_bytes!("../../../assets/icons/undo-2.svg"),
    ),
    (
        "upload.svg",
        include_bytes!("../../../assets/icons/upload.svg"),
    ),
    (
        "waves.svg",
        include_bytes!("../../../assets/icons/waves.svg"),
    ),
    ("x.svg", include_bytes!("../../../assets/icons/x.svg")),
    (
        "zoom-in.svg",
        include_bytes!("../../../assets/icons/zoom-in.svg"),
    ),
    (
        "zoom-out.svg",
        include_bytes!("../../../assets/icons/zoom-out.svg"),
    ),
];

/// Load an icon by asset path (`icons/<name>.svg`) or bare name.
pub fn load(path: &str) -> Option<Cow<'static, [u8]>> {
    let name = path.strip_prefix("icons/").unwrap_or(path);
    ICONS
        .iter()
        .find(|(candidate, _)| *candidate == name)
        .map(|(_, bytes)| Cow::Borrowed(*bytes))
}

/// List icon file names in a directory (only `icons` is populated).
pub fn list(dir: &str) -> Vec<String> {
    if dir.trim_end_matches('/') == "icons" {
        ICONS.iter().map(|(name, _)| (*name).to_string()).collect()
    } else {
        Vec::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn load_accepts_icon_paths_and_returns_embedded_svg_bytes() {
        let via_path = load("icons/activity.svg").expect("activity icon exists");
        let bare = load("activity.svg").expect("bare icon name exists");
        assert_eq!(via_path.as_ref(), bare.as_ref());
        assert!(!via_path.is_empty());
        assert!(String::from_utf8_lossy(&via_path).contains("<svg"));
        assert!(load("icons/does-not-exist.svg").is_none());
        assert!(load("missing.svg").is_none());
        assert!(load("other/activity.svg").is_none());
    }

    #[test]
    fn list_returns_embedded_icon_names_only_for_the_icons_directory() {
        let names = list("icons");
        let trailing = list("icons/");
        assert_eq!(names, trailing);
        assert_eq!(names.len(), ICONS.len());
        assert!(names.iter().any(|name| name == "activity.svg"));
        assert!(names.iter().any(|name| name == "waves.svg"));
        assert!(names.iter().all(|name| name.ends_with(".svg")));
        assert!(list("fonts").is_empty());
        assert!(list("").is_empty());
        assert!(list("icons/extra").is_empty());
    }

    #[test]
    fn every_embedded_icon_is_unique_non_empty_and_loadable() {
        let mut seen = std::collections::HashSet::new();
        for (name, bytes) in ICONS {
            assert!(seen.insert(*name), "duplicate icon entry: {name}");
            assert!(!bytes.is_empty(), "empty icon entry: {name}");
            let loaded = load(name).expect("icon listed in ICONS is loadable");
            assert_eq!(loaded.as_ref(), *bytes);
        }
    }
}
