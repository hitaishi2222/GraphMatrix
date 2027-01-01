//! Figure export straight from the Rust figure model: an SVG is generated
//! from the same layout the on-screen renderer uses, then rasterised or
//! converted to the requested format.

use std::path::{Path, PathBuf};
use std::sync::Arc;

use gm_bridge::Figure;

const BUNDLED_FONTS: &[&[u8]] = &[
    include_bytes!("../../../assets/fonts/Inter-Regular.ttf"),
    include_bytes!("../../../assets/fonts/Inter-Medium.ttf"),
    include_bytes!("../../../assets/fonts/Inter-SemiBold.ttf"),
    include_bytes!("../../../assets/fonts/Inter-Bold.ttf"),
    include_bytes!("../../../assets/fonts/JetBrainsMono-Regular.ttf"),
    include_bytes!("../../../assets/fonts/JetBrainsMono-Medium.ttf"),
    include_bytes!("../../../assets/fonts/JetBrainsMono-SemiBold.ttf"),
    include_bytes!("../../../assets/fonts/JetBrainsMono-Bold.ttf"),
];

pub struct FigureExportOptions {
    pub width_mm: f64,
    pub height_mm: f64,
    pub dpi: f64,
    pub transparent: bool,
    pub format: String,
}

#[derive(serde::Deserialize)]
struct HeadlessExportRequest {
    figure: Figure,
    path: String,
    #[serde(default)]
    format: Option<String>,
    #[serde(default)]
    width_mm: Option<f64>,
    #[serde(default)]
    height_mm: Option<f64>,
    #[serde(default)]
    dpi: Option<f64>,
    #[serde(default)]
    transparent: bool,
}

/// Render one figure from a JSON request using the native GPUI/figure SVG
/// renderer. Returns the written path. Used by the headless `--headless-export`
/// mode so MCP/CLI exports match the desktop design.
pub fn export_figure_headless_json(request: &str) -> Result<String, String> {
    let req: HeadlessExportRequest =
        serde_json::from_str(request).map_err(|err| format!("invalid export request: {err}"))?;
    let mut path = PathBuf::from(req.path);
    let format = req
        .format
        .unwrap_or_else(|| {
            path.extension()
                .and_then(|ext| ext.to_str())
                .unwrap_or("png")
                .to_string()
        })
        .to_ascii_lowercase();
    if path.extension().is_none() {
        path.set_extension(&format);
    }
    let width_mm = req
        .width_mm
        .or_else(|| {
            (req.figure.width_mm > 0.0 && req.figure.width_mm.is_finite())
                .then_some(req.figure.width_mm)
        })
        .unwrap_or(100.0);
    let height_mm = req
        .height_mm
        .or_else(|| {
            (req.figure.height_mm > 0.0 && req.figure.height_mm.is_finite())
                .then_some(req.figure.height_mm)
        })
        .unwrap_or(75.0);
    let dpi = req
        .dpi
        .or_else(|| (req.figure.dpi > 0).then_some(req.figure.dpi as f64))
        .unwrap_or(300.0);
    let options = FigureExportOptions {
        width_mm,
        height_mm,
        dpi,
        transparent: req.transparent,
        format,
    };
    export_figure_file(&req.figure, &path, &options)?;
    Ok(path.to_string_lossy().into_owned())
}

fn svg_options() -> resvg::usvg::Options<'static> {
    let mut db = resvg::usvg::fontdb::Database::new();
    db.load_system_fonts();
    for font in BUNDLED_FONTS {
        db.load_font_data(font.to_vec());
    }
    resvg::usvg::Options {
        fontdb: Arc::new(db),
        font_family: "Inter".into(),
        ..Default::default()
    }
}

fn rasterize(
    svg: &str,
    width_px: u32,
    height_px: u32,
    opaque: bool,
) -> Result<image::RgbaImage, String> {
    let options = svg_options();
    let tree = resvg::usvg::Tree::from_str(svg, &options)
        .map_err(|err| format!("invalid generated SVG: {err}"))?;
    let size = tree.size();
    let mut pixmap = resvg::tiny_skia::Pixmap::new(width_px.max(1), height_px.max(1))
        .ok_or_else(|| "invalid export pixel size".to_string())?;
    if opaque {
        pixmap.fill(resvg::tiny_skia::Color::WHITE);
    }
    let sx = width_px as f32 / size.width().max(0.01);
    let sy = height_px as f32 / size.height().max(0.01);
    resvg::render(
        &tree,
        resvg::tiny_skia::Transform::from_scale(sx, sy),
        &mut pixmap.as_mut(),
    );
    let data = pixmap.data();
    let mut image = image::RgbaImage::new(width_px.max(1), height_px.max(1));
    for (index, px) in data.chunks_exact(4).enumerate() {
        let alpha = px[3];
        let (r, g, b) = if alpha == 0 || alpha == 255 {
            (px[0], px[1], px[2])
        } else {
            let a = alpha as u16;
            (
                ((px[0] as u16 * 255) / a).min(255) as u8,
                ((px[1] as u16 * 255) / a).min(255) as u8,
                ((px[2] as u16 * 255) / a).min(255) as u8,
            )
        };
        let x = (index as u32) % image.width();
        let y = (index as u32) / image.width();
        image.put_pixel(x, y, image::Rgba([r, g, b, alpha]));
    }
    Ok(image)
}

fn tool_path(env: &str, names: &[&str]) -> Option<PathBuf> {
    if let Ok(value) = std::env::var(env) {
        let path = PathBuf::from(value);
        if path.exists() {
            return Some(path);
        }
    }
    let exe_dir = std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(Path::to_path_buf));
    for name in names {
        let direct = PathBuf::from(name);
        if direct.is_absolute() && direct.exists() {
            return Some(direct);
        }
        if let Some(dir) = &exe_dir {
            for base in [
                dir.clone(),
                dir.join("resources"),
                dir.join("resources").join("bin"),
                dir.join("bin"),
            ] {
                let candidate = base.join(name);
                if candidate.exists() {
                    return Some(candidate);
                }
            }
            if cfg!(target_os = "macos") {
                let candidate = dir.join("../Resources").join(name);
                if candidate.exists() {
                    return Some(candidate);
                }
            }
        }
        if let Ok(path_var) = std::env::var("PATH") {
            for dir in std::env::split_paths(&path_var) {
                let candidate = dir.join(name);
                if candidate.exists() {
                    return Some(candidate);
                }
            }
        }
        let home = std::env::var_os("HOME").or_else(|| std::env::var_os("USERPROFILE"));
        if let Some(home) = home {
            for rel in [".cargo/bin", ".local/bin"] {
                let candidate = PathBuf::from(&home).join(rel).join(name);
                if candidate.exists() {
                    return Some(candidate);
                }
            }
        }
    }
    None
}

fn convert_with_rsvg(svg: &str, path: &Path, format: &str) -> Result<(), String> {
    let Some(bin) = tool_path(
        "GRAPHMATRIX_RSVG",
        &["rsvg-convert", "/usr/bin/rsvg-convert"],
    ) else {
        return Err("rsvg-convert is required for PDF/EPS export".into());
    };
    let stamp = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    let tmp = std::env::temp_dir().join(format!(
        "graphmatrix-export-{}-{stamp}.svg",
        std::process::id()
    ));
    std::fs::write(&tmp, svg).map_err(|err| format!("write temp SVG: {err}"))?;
    let output = std::process::Command::new(&bin)
        .arg("-f")
        .arg(format)
        .arg("-o")
        .arg(path)
        .arg(&tmp)
        .output();
    let _ = std::fs::remove_file(&tmp);
    let output = output.map_err(|err| format!("run rsvg-convert: {err}"))?;
    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr);
        return Err(format!("rsvg-convert failed: {}", stderr.trim()));
    }
    Ok(())
}

fn write_typed<S: AsRef<[u8]>>(path: &Path, data: S) -> Result<(), String> {
    if let Some(parent) = path.parent()
        && !parent.as_os_str().is_empty()
    {
        std::fs::create_dir_all(parent).map_err(|err| format!("create folder: {err}"))?;
    }
    std::fs::write(path, data).map_err(|err| format!("write {}: {err}", path.display()))
}

pub(crate) fn export_figure_file(
    fig: &Figure,
    path: &Path,
    options: &FigureExportOptions,
) -> Result<u64, String> {
    let format = options.format.to_ascii_lowercase();
    let svg = gm_figure::figure_svg(
        fig,
        &gm_figure::SvgOptions {
            transparent: options.transparent,
        },
    );
    let width_px = ((options.width_mm / 25.4) * options.dpi).round().max(1.0) as u32;
    let height_px = ((options.height_mm / 25.4) * options.dpi).round().max(1.0) as u32;
    match format.as_str() {
        "svg" => write_typed(path, svg.as_bytes())?,
        "png" => {
            let image = rasterize(&svg, width_px, height_px, false)?;
            image
                .save_with_format(path, image::ImageFormat::Png)
                .map_err(|err| format!("write PNG: {err}"))?;
        }
        "jpg" | "jpeg" => {
            let image = rasterize(&svg, width_px, height_px, true)?;
            let rgb = image::DynamicImage::ImageRgba8(image).to_rgb8();
            rgb.save_with_format(path, image::ImageFormat::Jpeg)
                .map_err(|err| format!("write JPEG: {err}"))?;
        }
        "tif" | "tiff" => {
            let image = rasterize(&svg, width_px, height_px, options.transparent)?;
            image
                .save_with_format(path, image::ImageFormat::Tiff)
                .map_err(|err| format!("write TIFF: {err}"))?;
        }
        "pdf" => convert_with_rsvg(&svg, path, "pdf")?,
        "eps" => convert_with_rsvg(&svg, path, "eps")?,
        "ps" => convert_with_rsvg(&svg, path, "ps")?,
        other => return Err(format!("Unsupported figure export format '{other}'")),
    }
    let bytes = std::fs::metadata(path).map(|m| m.len()).unwrap_or(0);
    if bytes == 0 {
        return Err(format!(
            "export produced an empty file at {}",
            path.display()
        ));
    }
    Ok(bytes)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn demo_figure() -> Figure {
        gm_bridge::demo_snapshot().figure
    }

    #[test]
    fn exports_png_svg_and_pdf_from_the_rust_figure() {
        let fig = demo_figure();
        let dir = std::env::temp_dir().join(format!("gm-export-test-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let mut formats = vec!["svg", "png", "jpg", "tiff"];
        if tool_path(
            "GRAPHMATRIX_RSVG",
            &["rsvg-convert", "/usr/bin/rsvg-convert"],
        )
        .is_some()
        {
            formats.extend(["pdf", "eps"]);
        }
        for format in formats {
            let path = dir.join(format!("figure.{format}"));
            let options = FigureExportOptions {
                width_mm: 120.0,
                height_mm: 80.0,
                dpi: 120.0,
                transparent: false,
                format: format.to_string(),
            };
            let bytes = export_figure_file(&fig, &path, &options).unwrap();
            assert!(bytes > 100, "{format} export too small: {bytes}");
        }
        let _ = std::fs::remove_dir_all(&dir);
    }
}
