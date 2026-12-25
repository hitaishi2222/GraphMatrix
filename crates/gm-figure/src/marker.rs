//! Plot/legend marker shapes and their bridge symbol tokens.

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MarkerShape {
    Circle,
    Square,
    TriangleUp,
    TriangleDown,
    Diamond,
    Plus,
    Cross,
    Star,
}

/// Canonical bridge tokens accepted by the Python model (`SYMBOLS`).
pub const MARKER_TOKENS: [&str; 9] = ["o", "s", "^", "v", "d", "+", "x", "*", ""];

pub fn marker_shape(symbol: &str) -> Option<MarkerShape> {
    Some(match symbol.trim().to_ascii_lowercase().as_str() {
        "o" | "circle" | "round" | "dot" => MarkerShape::Circle,
        "s" | "square" => MarkerShape::Square,
        "^" | "triangle" | "triangle-up" | "triangle_up" => MarkerShape::TriangleUp,
        "v" | "triangle-down" | "triangle_down" => MarkerShape::TriangleDown,
        "d" | "diamond" => MarkerShape::Diamond,
        "+" | "plus" => MarkerShape::Plus,
        "x" | "cross" | "times" => MarkerShape::Cross,
        "*" | "star" => MarkerShape::Star,
        _ => return None,
    })
}

pub fn marker_token(symbol: &str) -> &'static str {
    match marker_shape(symbol) {
        Some(MarkerShape::Circle) => "o",
        Some(MarkerShape::Square) => "s",
        Some(MarkerShape::TriangleUp) => "^",
        Some(MarkerShape::TriangleDown) => "v",
        Some(MarkerShape::Diamond) => "d",
        Some(MarkerShape::Plus) => "+",
        Some(MarkerShape::Cross) => "x",
        Some(MarkerShape::Star) => "*",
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
        assert_eq!(next_marker_token("*"), "");
        assert_eq!(next_marker_token(""), "o");
    }
}
