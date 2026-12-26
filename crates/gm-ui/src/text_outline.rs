//! Converts UI text to SVG glyph outlines for effects GPUI's layout engine
//! does not expose (currently rotated axis labels). Bundled Inter and
//! JetBrains Mono outlines are always available; any other family is resolved
//! from the installed system fonts via fontdb.

use std::sync::LazyLock;

use gpui::SharedString;
use ttf_parser::{Face, OutlineBuilder};

pub const INTER_SEMIBOLD: &[u8] = include_bytes!("../../../assets/fonts/Inter-SemiBold.ttf");
pub const INTER_BOLD: &[u8] = include_bytes!("../../../assets/fonts/Inter-Bold.ttf");
pub const MONO_SEMIBOLD: &[u8] =
    include_bytes!("../../../assets/fonts/JetBrainsMono-SemiBold.ttf");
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

fn with_face_for_family<R>(
    family: &str,
    weight: u32,
    f: impl FnOnce(Face<'_>) -> R,
) -> Option<R> {
    if is_bundled_family(family) {
        let face = Face::parse(font_for_style(weight, family.to_ascii_lowercase().contains("mono")), 0).ok()?;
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
    if let Some(width) = with_face_for_family(family, weight, |face| measure_with_face(&face, text, size)) {
        return width;
    }
    measure_text_width_styled(text, size, weight, family.to_ascii_lowercase().contains("mono"))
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
    if hex.len() % 2 != 0 {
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

pub fn rotated_text_path_styled(
    text: &str,
    size: f32,
    weight: u32,
    mono: bool,
) -> SharedString {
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
        if let Some(svg) =
            with_face_for_family(&family, weight, |face| rotated_text_svg_from_face(&face, &text, size))
        {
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
