//! Converts UI text to SVG glyph outlines for effects GPUI's layout engine
//! does not expose (currently rotated axis labels). Bundled Inter and
//! JetBrains Mono outlines are always available; any other family is resolved
//! from the installed system fonts via fontdb.

use std::sync::LazyLock;

use gpui::SharedString;
use ttf_parser::{Face, OutlineBuilder};

pub const INTER_SEMIBOLD: &[u8] = include_bytes!("../../../assets/fonts/Inter-SemiBold.ttf");
pub const INTER_BOLD: &[u8] = include_bytes!("../../../assets/fonts/Inter-Bold.ttf");
pub const MONO_SEMIBOLD: &[u8] = include_bytes!("../../../assets/fonts/JetBrainsMono-SemiBold.ttf");
pub const MONO_BOLD: &[u8] = include_bytes!("../../../assets/fonts/JetBrainsMono-Bold.ttf");

static SYSTEM_FONTS: LazyLock<fontdb::Database> = LazyLock::new(|| {
    let mut db = fontdb::Database::new();
    db.load_system_fonts();
    db
});

struct SvgPath {
    d: String,
    pen: f32,
    ascender: f32,
}

impl SvgPath {
    fn xy(&self, x: f32, y: f32) -> (f32, f32) {
        (self.pen + x, self.ascender - y)
    }
}

impl OutlineBuilder for SvgPath {
    fn move_to(&mut self, x: f32, y: f32) {
        let (x, y) = self.xy(x, y);
        self.d.push_str(&format!("M{x:.1} {y:.1} "));
    }
    fn line_to(&mut self, x: f32, y: f32) {
        let (x, y) = self.xy(x, y);
        self.d.push_str(&format!("L{x:.1} {y:.1} "));
    }
    fn quad_to(&mut self, x1: f32, y1: f32, x: f32, y: f32) {
        let (x1, y1) = self.xy(x1, y1);
        let (x, y) = self.xy(x, y);
        self.d.push_str(&format!("Q{x1:.1} {y1:.1} {x:.1} {y:.1} "));
    }
    fn curve_to(&mut self, x1: f32, y1: f32, x2: f32, y2: f32, x: f32, y: f32) {
        let (x1, y1) = self.xy(x1, y1);
        let (x2, y2) = self.xy(x2, y2);
        let (x, y) = self.xy(x, y);
        self.d
            .push_str(&format!("C{x1:.1} {y1:.1} {x2:.1} {y2:.1} {x:.1} {y:.1} "));
    }
    fn close(&mut self) {
        self.d.push_str("Z ");
    }
}

fn font_for_style(weight: u32, mono: bool) -> &'static [u8] {
    match (mono, weight >= 700) {
        (true, true) => MONO_BOLD,
        (true, false) => MONO_SEMIBOLD,
        (false, true) => INTER_BOLD,
        (false, false) => INTER_SEMIBOLD,
    }
}

fn is_bundled_family(family: &str) -> bool {
    let lower = family.trim().to_ascii_lowercase();
    lower.is_empty() || lower == "inter" || lower.contains("jetbrains")
}

fn with_face_for_family<R>(family: &str, weight: u32, f: impl FnOnce(Face<'_>) -> R) -> Option<R> {
    if is_bundled_family(family) {
        let face = Face::parse(
            font_for_style(weight, family.to_ascii_lowercase().contains("mono")),
            0,
        )
        .ok()?;
        return Some(f(face));
    }
    let db = &*SYSTEM_FONTS;
    let query = fontdb::Query {
        families: &[fontdb::Family::Name(family.trim())],
        weight: fontdb::Weight(weight.clamp(1, 1000) as u16),
        stretch: fontdb::Stretch::Normal,
        style: fontdb::Style::Normal,
    };
    let id = db.query(&query)?;
    db.with_face_data(id, |data, index| {
        let face = Face::parse(data, index).ok()?;
        Some(f(face))
    })
    .flatten()
}

fn measure_with_face(face: &Face<'_>, text: &str, size: f32) -> f32 {
    let scale = size / face.units_per_em() as f32;
    let mut pen = 0.0f32;
    for ch in text.chars() {
        if let Some(gid) = face.glyph_index(ch) {
            pen += face.glyph_hor_advance(gid).unwrap_or(0) as f32;
        }
    }
    pen * scale
}

/// Advance width of `text` in logical pixels.
pub fn measure_text_width(text: &str, size: f32, weight: u32) -> f32 {
    measure_text_width_styled(text, size, weight, false)
}

pub fn measure_text_width_styled(text: &str, size: f32, weight: u32, mono: bool) -> f32 {
    let Ok(face) = Face::parse(font_for_style(weight, mono), 0) else {
        return text.chars().count() as f32 * size * 0.56;
    };
    measure_with_face(&face, text, size)
}

/// Advance width using an installed system font family (falling back to the
/// bundled faces when the family cannot be resolved).
pub fn measure_text_width_for_family(text: &str, size: f32, weight: u32, family: &str) -> f32 {
    if let Some(width) =
        with_face_for_family(family, weight, |face| measure_with_face(&face, text, size))
    {
        return width;
    }
    measure_text_width_styled(
        text,
        size,
        weight,
        family.to_ascii_lowercase().contains("mono"),
    )
}

fn rotated_text_svg_from_face(face: &Face<'_>, text: &str, size: f32) -> Vec<u8> {
    let upem = face.units_per_em() as f32;
    let scale = size / upem;
    let ascender = face.ascender() as f32;
    let descender = face.descender() as f32;
    let line_h = (ascender - descender) * scale;
    let mut builder = SvgPath {
        d: String::new(),
        pen: 0.0,
        ascender,
    };
    let mut advance_total = 0.0f32;
    for ch in text.chars() {
        let Some(gid) = face.glyph_index(ch) else {
            continue;
        };
        builder.pen = advance_total;
        let _ = face.outline_glyph(gid, &mut builder);
        advance_total += face.glyph_hor_advance(gid).unwrap_or(0) as f32;
    }
    let width_px = advance_total * scale;
    let pad = 1.0f32;
    let out_w = line_h + pad * 2.0;
    let out_h = width_px.max(1.0) + pad * 2.0;
    let svg = format!(
        r##"<svg xmlns="http://www.w3.org/2000/svg" width="{out_w:.2}" height="{out_h:.2}" viewBox="0 0 {out_w:.2} {out_h:.2}"><g transform="translate({pad:.2},{:.2}) translate(0,{width_px:.2}) rotate(-90) scale({scale:.6})"><path d="{}" fill="#000000" fill-rule="nonzero"/></g></svg>"##,
        pad, builder.d
    );
    svg.into_bytes()
}

/// Build an SVG with outlined text rotated -90° (reads bottom-to-top). The
/// resulting asset is alpha-masked and tinted by GPUI via `text_color`.
pub fn rotated_text_svg(text: &str, size: f32, weight: u32) -> Vec<u8> {
    rotated_text_svg_styled(text, size, weight, false)
}

pub fn rotated_text_svg_styled(text: &str, size: f32, weight: u32, mono: bool) -> Vec<u8> {
    let Ok(face) = Face::parse(font_for_style(weight, mono), 0) else {
        return Vec::new();
    };
    rotated_text_svg_from_face(&face, text, size)
}

fn hex_encode(text: &str) -> String {
    text.bytes().map(|b| format!("{b:02x}")).collect()
}

fn decode_hex(hex: &str) -> Option<String> {
    if !hex.len().is_multiple_of(2) {
        return None;
    }
    let chars: Vec<char> = hex.chars().collect();
    let mut bytes = Vec::with_capacity(hex.len() / 2);
    let mut i = 0;
    while i + 1 < chars.len() {
        let hi = chars[i].to_digit(16)?;
        let lo = chars[i + 1].to_digit(16)?;
        bytes.push(((hi << 4) | lo) as u8);
        i += 2;
    }
    String::from_utf8(bytes).ok()
}

/// Asset path for a rotated label, parsed back by [`load_dynamic_asset`].
pub fn rotated_text_path(text: &str, size: f32, weight: u32) -> SharedString {
    rotated_text_path_styled(text, size, weight, false)
}

pub fn rotated_text_path_styled(text: &str, size: f32, weight: u32, mono: bool) -> SharedString {
    let prefix = if mono { "dyn/rotm" } else { "dyn/rot" };
    SharedString::from(format!(
        "{prefix}/{}/{}/{}.svg",
        (size * 10.0).round() as u32,
        weight,
        hex_encode(text)
    ))
}

/// Asset path for a rotated label using an arbitrary font family.
pub fn rotated_text_path_for_family(
    text: &str,
    size: f32,
    weight: u32,
    family: &str,
) -> SharedString {
    SharedString::from(format!(
        "dyn/rotf/{}/{}/{}/{}.svg",
        (size * 10.0).round() as u32,
        weight,
        hex_encode(family.trim()),
        hex_encode(text)
    ))
}

/// Resolve a dynamic asset path generated by [`rotated_text_path`].
pub fn load_dynamic_asset(path: &str) -> Option<Vec<u8>> {
    if let Some(rest) = path.strip_prefix("dyn/rotf/") {
        let rest = rest.strip_suffix(".svg")?;
        let mut parts = rest.splitn(4, '/');
        let size = parts.next()?.parse::<f32>().ok()? / 10.0;
        let weight = parts.next()?.parse::<u32>().ok()?;
        let family = decode_hex(parts.next()?)?;
        let text = decode_hex(parts.next()?)?;
        if let Some(svg) = with_face_for_family(&family, weight, |face| {
            rotated_text_svg_from_face(&face, &text, size)
        }) {
            return Some(svg);
        }
        return Some(rotated_text_svg_styled(
            &text,
            size,
            weight,
            family.to_ascii_lowercase().contains("mono"),
        ));
    }
    let (rest, mono) = if let Some(rest) = path.strip_prefix("dyn/rotm/") {
        (rest, true)
    } else {
        (path.strip_prefix("dyn/rot/")?, false)
    };
    let rest = rest.strip_suffix(".svg")?;
    let mut parts = rest.splitn(3, '/');
    let size = parts.next()?.parse::<f32>().ok()? / 10.0;
    let weight = parts.next()?.parse::<u32>().ok()?;
    let text = decode_hex(parts.next()?)?;
    Some(rotated_text_svg_styled(&text, size, weight, mono))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn svg_attr(svg: &str, name: &str) -> f32 {
        let prefix = format!("{name}=\"");
        let start = svg.find(&prefix).expect("attribute exists") + prefix.len();
        let end = svg[start..].find('"').expect("closing quote") + start;
        svg[start..end].parse::<f32>().expect("numeric attribute")
    }

    #[test]
    fn text_measurement_is_monotonic_in_length_size_and_family() {
        assert_eq!(measure_text_width("", 12.0, 600), 0.0);
        let a = measure_text_width("A", 12.0, 600);
        let ab = measure_text_width("AB", 12.0, 600);
        let abc = measure_text_width("ABC", 12.0, 600);
        assert!(a > 0.0);
        assert!(a < ab && ab < abc);
        let doubled = measure_text_width("Amplitude", 24.0, 600);
        let single = measure_text_width("Amplitude", 12.0, 600);
        assert!((doubled - single * 2.0).abs() < 1e-3);

        let mono_i = measure_text_width_styled("iiii", 12.0, 600, true);
        let mono_w = measure_text_width_styled("WWWW", 12.0, 600, true);
        assert!((mono_i - mono_w).abs() < 1e-4);
        let sans_i = measure_text_width_styled("iiii", 12.0, 600, false);
        let sans_w = measure_text_width_styled("WWWW", 12.0, 600, false);
        assert!(sans_w > sans_i);
        assert!(
            (measure_text_width_for_family("Amplitude", 12.0, 600, "Inter")
                - measure_text_width("Amplitude", 12.0, 600))
            .abs()
                < 1e-4
        );
        assert!(
            (measure_text_width_for_family("Amplitude", 12.0, 600, "JetBrains Mono")
                - measure_text_width_styled("Amplitude", 12.0, 600, true))
            .abs()
                < 1e-4
        );
    }

    #[test]
    fn rotated_text_svg_is_deterministic_and_changes_with_size_and_content() {
        let svg = String::from_utf8(rotated_text_svg("Amplitude (a.u.)", 11.5, 600))
            .expect("outlined svg is utf8");
        assert!(svg.starts_with("<svg xmlns=\"http://www.w3.org/2000/svg\""));
        assert!(svg.contains("rotate(-90)"));
        assert!(svg.contains("fill=\"#000000\""));
        assert!(svg.contains("<path d=\"M"));
        assert!(svg_attr(&svg, "width") > 0.0);
        assert!(svg_attr(&svg, "height") > 0.0);
        assert_eq!(
            rotated_text_svg("Amplitude (a.u.)", 11.5, 600),
            svg.as_bytes()
        );
        let larger = String::from_utf8(rotated_text_svg("Amplitude (a.u.)", 20.0, 600)).unwrap();
        assert!(svg_attr(&larger, "width") > svg_attr(&svg, "width"));
        assert!(svg_attr(&larger, "height") > svg_attr(&svg, "height"));
        let other = String::from_utf8(rotated_text_svg("Frequency", 11.5, 600)).unwrap();
        assert_ne!(other, svg);
        let bold = rotated_text_svg("Amplitude (a.u.)", 11.5, 700);
        assert_ne!(bold, svg.as_bytes());
        let mono = rotated_text_svg_styled("Amplitude (a.u.)", 11.5, 600, true);
        assert!(String::from_utf8(mono).unwrap().contains("rotate(-90)"));
    }

    #[test]
    fn rotated_text_paths_roundtrip_for_regular_mono_and_family_faces() {
        let regular_path = rotated_text_path("Amplitude (a.u.)", 11.5, 600);
        assert!(regular_path.starts_with("dyn/rot/115/600/"));
        assert!(regular_path.ends_with(".svg"));
        let loaded = load_dynamic_asset(&regular_path).expect("regular path resolves");
        assert_eq!(loaded, rotated_text_svg("Amplitude (a.u.)", 11.5, 600));

        let mono_path = rotated_text_path_styled("Amplitude (a.u.)", 11.5, 600, true);
        assert!(mono_path.starts_with("dyn/rotm/115/600/"));
        assert_eq!(
            load_dynamic_asset(&mono_path).expect("mono path resolves"),
            rotated_text_svg_styled("Amplitude (a.u.)", 11.5, 600, true)
        );

        let family_path = rotated_text_path_for_family("Peak", 10.0, 700, " Inter ");
        assert!(family_path.starts_with("dyn/rotf/100/700/"));
        assert!(family_path.contains("/496e746572/"));
        assert_eq!(
            load_dynamic_asset(&family_path).expect("family path resolves"),
            rotated_text_svg("Peak", 10.0, 700)
        );
        let mono_family_path = rotated_text_path_for_family("Peak", 10.0, 600, "JetBrains Mono");
        assert_eq!(
            load_dynamic_asset(&mono_family_path).expect("mono family path resolves"),
            rotated_text_svg_styled("Peak", 10.0, 600, true)
        );

        let rounded = rotated_text_path("Axis", 12.34, 400);
        assert!(rounded.contains("/123/400/"));
        assert_eq!(
            load_dynamic_asset(&rounded).expect("rounded size resolves"),
            rotated_text_svg("Axis", 12.3, 400)
        );
    }

    #[test]
    fn malformed_dynamic_asset_paths_return_none_and_hex_roundtrips() {
        assert_eq!(load_dynamic_asset("icons/activity.svg"), None);
        assert_eq!(load_dynamic_asset("dyn/rot/115/600/41"), None);
        assert_eq!(load_dynamic_asset("dyn/rot/115/600/zz.svg"), None);
        assert_eq!(load_dynamic_asset("dyn/rot/115/600/abc.svg"), None);
        assert_eq!(load_dynamic_asset("dyn/rot/xyz/600/41.svg"), None);
        assert_eq!(load_dynamic_asset("dyn/rot/115/xyz/41.svg"), None);
        assert_eq!(load_dynamic_asset("dyn/rotm/115/600/4.svg"), None);
        assert!(load_dynamic_asset("dyn/rotf/100/600/496e746572/41.svg").is_some());
        assert_eq!(load_dynamic_asset("dyn/rotf/100/600/zz/41.svg"), None);

        let text = "Peak μm → 10⁻¹";
        assert_eq!(decode_hex(&hex_encode(text)).as_deref(), Some(text));
        assert_eq!(decode_hex("0"), None);
        assert_eq!(decode_hex("zz"), None);
    }

    #[test]
    fn bundled_family_and_weight_face_selection_are_stable() {
        assert!(is_bundled_family(""));
        assert!(is_bundled_family(" Inter "));
        assert!(is_bundled_family("JetBrains Mono"));
        assert!(is_bundled_family("jetbrains"));
        assert!(!is_bundled_family("Arial"));
        assert_eq!(font_for_style(400, false), INTER_SEMIBOLD);
        assert_eq!(font_for_style(700, false), INTER_BOLD);
        assert_eq!(font_for_style(400, true), MONO_SEMIBOLD);
        assert_eq!(font_for_style(700, true), MONO_BOLD);
        assert_ne!(font_for_style(400, false), INTER_BOLD);
        assert_ne!(font_for_style(400, true), INTER_SEMIBOLD);
    }
}
