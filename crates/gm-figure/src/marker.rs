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

fn regular_polygon(cx: f32, cy: f32, r: f32, sides: usize, start_deg: f32) -> Vec<(f32, f32)> {
    (0..sides)
        .map(|i| {
            let a = (start_deg + i as f32 * 360.0 / sides as f32).to_radians();
            (cx + r * a.cos(), cy + r * a.sin())
        })
        .collect()
}

pub fn marker_polygon(shape: MarkerShape, cx: f32, cy: f32, r: f32) -> Vec<(f32, f32)> {
    match shape {
        MarkerShape::Circle => regular_polygon(cx, cy, r, 24, 0.0),
        MarkerShape::Point => regular_polygon(cx, cy, r * 0.55, 16, 0.0),
        MarkerShape::Square => {
            let s = r * 0.82;
            vec![
                (cx - s, cy - s),
                (cx + s, cy - s),
                (cx + s, cy + s),
                (cx - s, cy + s),
            ]
        }
        MarkerShape::Pixel => {
            let s = r * 0.45;
            vec![
                (cx - s, cy - s),
                (cx + s, cy - s),
                (cx + s, cy + s),
                (cx - s, cy + s),
            ]
        }
        MarkerShape::TriangleUp => vec![
            (cx, cy - r),
            (cx + r * 0.95, cy + r * 0.78),
            (cx - r * 0.95, cy + r * 0.78),
        ],
        MarkerShape::TriangleDown => vec![
            (cx, cy + r),
            (cx + r * 0.95, cy - r * 0.78),
            (cx - r * 0.95, cy - r * 0.78),
        ],
        MarkerShape::TriangleLeft => vec![
            (cx - r, cy),
            (cx + r * 0.78, cy - r * 0.95),
            (cx + r * 0.78, cy + r * 0.95),
        ],
        MarkerShape::TriangleRight => vec![
            (cx + r, cy),
            (cx - r * 0.78, cy - r * 0.95),
            (cx - r * 0.78, cy + r * 0.95),
        ],
        MarkerShape::Diamond => vec![
            (cx, cy - r),
            (cx + r * 0.85, cy),
            (cx, cy + r),
            (cx - r * 0.85, cy),
        ],
        MarkerShape::ThinDiamond => vec![
            (cx, cy - r),
            (cx + r * 0.5, cy),
            (cx, cy + r),
            (cx - r * 0.5, cy),
        ],
        MarkerShape::Pentagon => regular_polygon(cx, cy, r * 0.95, 5, -90.0),
        MarkerShape::Hexagon => regular_polygon(cx, cy, r * 0.95, 6, -90.0),
        MarkerShape::HexagonRotated => regular_polygon(cx, cy, r * 0.95, 6, 0.0),
        MarkerShape::Octagon => regular_polygon(cx, cy, r * 0.92, 8, 22.5),
        MarkerShape::Star => (0..10)
            .map(|i| {
                let a = -std::f32::consts::FRAC_PI_2 + i as f32 * std::f32::consts::TAU / 10.0;
                let radius = if i % 2 == 0 { r } else { r * 0.42 };
                (cx + radius * a.cos(), cy + radius * a.sin())
            })
            .collect(),
        MarkerShape::FilledPlus => {
            let a = r * 0.33;
            vec![
                (cx - a, cy - r),
                (cx + a, cy - r),
                (cx + a, cy - a),
                (cx + r, cy - a),
                (cx + r, cy + a),
                (cx + a, cy + a),
                (cx + a, cy + r),
                (cx - a, cy + r),
                (cx - a, cy + a),
                (cx - r, cy + a),
                (cx - r, cy - a),
                (cx - a, cy - a),
            ]
        }
        MarkerShape::FilledCross => vec![
            (cx - r * 0.5, cy - r),
            (cx, cy - r * 0.5),
            (cx + r * 0.5, cy - r),
            (cx + r, cy - r * 0.5),
            (cx + r * 0.5, cy),
            (cx + r, cy + r * 0.5),
            (cx + r * 0.5, cy + r),
            (cx, cy + r * 0.5),
            (cx - r * 0.5, cy + r),
            (cx - r, cy + r * 0.5),
            (cx - r * 0.5, cy),
            (cx - r, cy - r * 0.5),
        ],
        MarkerShape::Plus
        | MarkerShape::Cross
        | MarkerShape::VLine
        | MarkerShape::HLine
        | MarkerShape::TriDownLine
        | MarkerShape::TriUpLine
        | MarkerShape::TriLeftLine
        | MarkerShape::TriRightLine => Vec::new(),
    }
}

#[allow(clippy::type_complexity)]
pub fn marker_segments(
    shape: MarkerShape,
    cx: f32,
    cy: f32,
    r: f32,
) -> Option<Vec<((f32, f32), (f32, f32))>> {
    Some(match shape {
        MarkerShape::Plus => vec![((cx - r, cy), (cx + r, cy)), ((cx, cy - r), (cx, cy + r))],
        MarkerShape::Cross => {
            let d = r * 0.8;
            vec![
                ((cx - d, cy - d), (cx + d, cy + d)),
                ((cx - d, cy + d), (cx + d, cy - d)),
            ]
        }
        MarkerShape::VLine => vec![((cx, cy - r), (cx, cy + r))],
        MarkerShape::HLine => vec![((cx - r, cy), (cx + r, cy))],
        MarkerShape::TriUpLine => vec![
            ((cx, cy), (cx, cy - r)),
            ((cx, cy), (cx - r * 0.8, cy + r * 0.5)),
            ((cx, cy), (cx + r * 0.8, cy + r * 0.5)),
        ],
        MarkerShape::TriDownLine => vec![
            ((cx, cy), (cx, cy + r)),
            ((cx, cy), (cx - r * 0.8, cy - r * 0.5)),
            ((cx, cy), (cx + r * 0.8, cy - r * 0.5)),
        ],
        MarkerShape::TriLeftLine => vec![
            ((cx, cy), (cx - r, cy)),
            ((cx, cy), (cx + r * 0.5, cy - r * 0.8)),
            ((cx, cy), (cx + r * 0.5, cy + r * 0.8)),
        ],
        MarkerShape::TriRightLine => vec![
            ((cx, cy), (cx + r, cy)),
            ((cx, cy), (cx - r * 0.5, cy - r * 0.8)),
            ((cx, cy), (cx - r * 0.5, cy + r * 0.8)),
        ],
        _ => return None,
    })
}

pub fn marker_is_solid(shape: MarkerShape) -> bool {
    matches!(
        shape,
        MarkerShape::Point
            | MarkerShape::Pixel
            | MarkerShape::FilledPlus
            | MarkerShape::FilledCross
    )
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
        let shapes = MARKER_TOKENS
            .iter()
            .filter(|token| !token.is_empty())
            .count();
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
