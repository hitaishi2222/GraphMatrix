//! Plot/legend marker shapes and their bridge symbol tokens.

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MarkerShape {
    Circle,
    Square,
    TriangleUp,
    TriangleDown,
    TriangleLeft,
    TriangleRight,
    Diamond,
    ThinDiamond,
    Pentagon,
    Hexagon,
    HexagonRotated,
    Octagon,
    Star,
    Plus,
    Cross,
    FilledPlus,
    FilledCross,
    Point,
    Pixel,
    VLine,
    HLine,
    TriDownLine,
    TriUpLine,
    TriLeftLine,
    TriRightLine,
}

/// Canonical bridge tokens accepted by the Python model (`SYMBOLS`).
pub const MARKER_TOKENS: [&str; 26] = [
    "o", "s", "^", "v", "<", ">", "D", "d", "p", "h", "H", "8", "*", "+", "x", "P", "X", ".", ",",
    "|", "_", "1", "2", "3", "4", "",
];

pub fn marker_shape(symbol: &str) -> Option<MarkerShape> {
    let raw = symbol.trim();
    // The first group is case sensitive: matplotlib distinguishes d/D, h/H,
    // p/P, x/X.
    Some(match raw {
        "D" => MarkerShape::Diamond,
        "d" => MarkerShape::ThinDiamond,
        "P" => MarkerShape::FilledPlus,
        "X" => MarkerShape::FilledCross,
        "H" => MarkerShape::HexagonRotated,
        "h" => MarkerShape::Hexagon,
        "p" => MarkerShape::Pentagon,
        "8" => MarkerShape::Octagon,
        "1" => MarkerShape::TriDownLine,
        "2" => MarkerShape::TriUpLine,
        "3" => MarkerShape::TriLeftLine,
        "4" => MarkerShape::TriRightLine,
        "." => MarkerShape::Point,
        "," => MarkerShape::Pixel,
        "|" => MarkerShape::VLine,
        "_" => MarkerShape::HLine,
        "<" => MarkerShape::TriangleLeft,
        ">" => MarkerShape::TriangleRight,
        _ => match raw.to_ascii_lowercase().as_str() {
            "o" | "circle" | "round" | "dot" => MarkerShape::Circle,
            "s" | "square" => MarkerShape::Square,
            "^" | "triangle" | "triangle-up" | "triangle_up" => MarkerShape::TriangleUp,
            "v" | "triangle-down" | "triangle_down" => MarkerShape::TriangleDown,
            "triangle-left" | "triangle_left" => MarkerShape::TriangleLeft,
            "triangle-right" | "triangle_right" => MarkerShape::TriangleRight,
            "diamond" => MarkerShape::ThinDiamond,
            "pentagon" => MarkerShape::Pentagon,
            "hexagon" => MarkerShape::Hexagon,
            "hexagon-rotated" | "hexagon_rotated" => MarkerShape::HexagonRotated,
            "octagon" => MarkerShape::Octagon,
            "+" | "plus" => MarkerShape::Plus,
            "x" | "cross" | "times" => MarkerShape::Cross,
            "*" | "star" => MarkerShape::Star,
            "filled-plus" | "filled_plus" => MarkerShape::FilledPlus,
            "filled-x" | "filled_x" => MarkerShape::FilledCross,
            "point" => MarkerShape::Point,
            "pixel" => MarkerShape::Pixel,
            "vline" | "vertical-line" => MarkerShape::VLine,
            "hline" | "horizontal-line" => MarkerShape::HLine,
            "tri-down" | "tri_down" => MarkerShape::TriDownLine,
            "tri-up" | "tri_up" => MarkerShape::TriUpLine,
            "tri-left" | "tri_left" => MarkerShape::TriLeftLine,
            "tri-right" | "tri_right" => MarkerShape::TriRightLine,
            _ => return None,
        },
    })
}

pub fn marker_token(symbol: &str) -> &'static str {
    match marker_shape(symbol) {
        Some(MarkerShape::Circle) => "o",
        Some(MarkerShape::Square) => "s",
        Some(MarkerShape::TriangleUp) => "^",
        Some(MarkerShape::TriangleDown) => "v",
        Some(MarkerShape::TriangleLeft) => "<",
        Some(MarkerShape::TriangleRight) => ">",
        Some(MarkerShape::Diamond) => "D",
        Some(MarkerShape::ThinDiamond) => "d",
        Some(MarkerShape::Pentagon) => "p",
        Some(MarkerShape::Hexagon) => "h",
        Some(MarkerShape::HexagonRotated) => "H",
        Some(MarkerShape::Octagon) => "8",
        Some(MarkerShape::Star) => "*",
        Some(MarkerShape::Plus) => "+",
        Some(MarkerShape::Cross) => "x",
        Some(MarkerShape::FilledPlus) => "P",
        Some(MarkerShape::FilledCross) => "X",
        Some(MarkerShape::Point) => ".",
        Some(MarkerShape::Pixel) => ",",
        Some(MarkerShape::VLine) => "|",
        Some(MarkerShape::HLine) => "_",
        Some(MarkerShape::TriDownLine) => "1",
        Some(MarkerShape::TriUpLine) => "2",
        Some(MarkerShape::TriLeftLine) => "3",
        Some(MarkerShape::TriRightLine) => "4",
        None => "",
    }
}

pub fn next_marker_token(symbol: &str) -> &'static str {
    let current = marker_token(symbol);
    let index = MARKER_TOKENS
        .iter()
        .position(|token| *token == current)
        .unwrap_or(0);
    MARKER_TOKENS[(index + 1) % MARKER_TOKENS.len()]
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn normalizes_both_snapshot_and_model_symbol_names() {
        assert_eq!(marker_shape("circle"), Some(MarkerShape::Circle));
        assert_eq!(marker_shape("o"), Some(MarkerShape::Circle));
        assert_eq!(marker_shape("triangle"), Some(MarkerShape::TriangleUp));
        assert_eq!(marker_shape("^"), Some(MarkerShape::TriangleUp));
        assert_eq!(marker_shape(""), None);
        assert_eq!(marker_token("square"), "s");
        assert_eq!(next_marker_token("circle"), "s");
        assert_eq!(next_marker_token("4"), "");
        assert_eq!(next_marker_token(""), "o");
    }

    #[test]
    fn the_marker_grid_offers_at_least_25_shapes() {
        let shapes = MARKER_TOKENS.iter().filter(|token| !token.is_empty()).count();
        assert!(shapes >= 25);
        assert_eq!(MARKER_TOKENS.len(), 26);
        assert_eq!(MARKER_TOKENS.last(), Some(&""));
        // Every token resolves to a distinct shape (or None for the empty slot).
        let mut kinds: Vec<Option<MarkerShape>> = MARKER_TOKENS
            .iter()
            .map(|token| marker_shape(token))
            .collect();
        assert_eq!(kinds.pop(), Some(None));
        for expected in MARKER_TOKENS.iter().filter(|token| !token.is_empty()) {
            assert_eq!(marker_token(expected), *expected);
        }
        let mut sorted = kinds.clone();
        sorted.sort_by_key(|shape| format!("{shape:?}"));
        sorted.dedup();
        assert_eq!(sorted.len(), kinds.len());
    }
}
