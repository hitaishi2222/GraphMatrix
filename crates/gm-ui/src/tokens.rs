//! Precision Instrument design tokens.
//!
//! Values transcribed from `ui_plan.fig` (page 02 · Design System and the
//! nine product frames). Keep raw hexes in this module only; widgets and
//! workspaces consume semantic roles through [`Theme`].

use std::sync::atomic::{AtomicU32, Ordering};

use gpui::{FontWeight, Rgba, rgb};

static UI_ZOOM_PERCENT: AtomicU32 = AtomicU32::new(100);
static HIGH_CONTRAST: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);
static REDUCED_MOTION: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

/// Toggle the high-contrast accessible palette.
pub fn set_high_contrast(enabled: bool) {
    HIGH_CONTRAST.store(enabled, Ordering::Relaxed);
}

pub fn high_contrast() -> bool {
    HIGH_CONTRAST.load(Ordering::Relaxed)
}

/// Request reduced motion (disables blinking/animated caret and transitions).
pub fn set_reduced_motion(enabled: bool) {
    REDUCED_MOTION.store(enabled, Ordering::Relaxed);
}

pub fn reduced_motion() -> bool {
    REDUCED_MOTION.load(Ordering::Relaxed)
}

pub const UI_ZOOM_MIN: u32 = 50;
pub const UI_ZOOM_MAX: u32 = 200;

pub fn set_ui_zoom_percent(percent: u32) {
    UI_ZOOM_PERCENT.store(percent.clamp(UI_ZOOM_MIN, UI_ZOOM_MAX), Ordering::Relaxed);
}

pub fn ui_zoom_percent() -> u32 {
    UI_ZOOM_PERCENT.load(Ordering::Relaxed)
}

pub fn ui_scale() -> f32 {
    ui_zoom_percent() as f32 / 100.0
}

/// Design-space pixels scaled by the user's UI zoom preference.
pub fn px(value: f32) -> gpui::Pixels {
    gpui::px(value * ui_scale())
}

pub const FONT_SANS: &str = "Inter";
pub const FONT_MONO: &str = "JetBrains Mono";

pub const MENU_BAR: f32 = 40.0;
pub const TOOLBAR: f32 = 46.0;
pub const STATUS_BAR: f32 = 26.0;
pub const NAV: f32 = 216.0;
pub const INSPECTOR: f32 = 308.0;
pub const INSPECTOR_RAIL: f32 = 42.0;
pub const CANVAS_TAB_BAR: f32 = 36.0;
pub const SHEET_TAB_BAR: f32 = 32.0;
pub const DIALOG: f32 = 684.0;

pub const RADIUS_XS: f32 = 4.0;
pub const RADIUS_SM: f32 = 6.0;
pub const RADIUS_MD: f32 = 8.0;
pub const RADIUS_LG: f32 = 10.0;
pub const RADIUS_XL: f32 = 14.0;

#[derive(Clone, Copy, Debug)]
pub struct Palette {
    pub bg_base: u32,
    pub bg_chrome: u32,
    pub bg_panel: u32,
    pub bg_input: u32,
    pub bg_elevated: u32,
    pub bg_popover: u32,
    pub bg_card: u32,
    pub bg_workspace: u32,
    pub bg_cell: u32,
    pub bg_row_header: u32,
    pub bg_column_header: u32,
    pub bg_selection_row: u32,
    pub bg_selection_tint: u32,
    pub bg_hover: u32,
    pub bg_selected_cell: u32,
    pub border_subtle: u32,
    pub border_strong: u32,
    pub text_primary: u32,
    pub text_secondary: u32,
    pub text_tertiary: u32,
    pub text_muted: u32,
    pub accent: u32,
    pub accent_text: u32,
    pub accent_soft: u32,
    pub accent_border: u32,
    pub on_accent: u32,
    pub amber: u32,
    pub amber_soft: u32,
    pub danger: u32,
    pub danger_soft: u32,
    pub violet: u32,
    pub violet_soft: u32,
    pub success: u32,
    pub success_soft: u32,
    pub canvas_bg: u32,
    pub grid_minor: u32,
    pub grid_major: u32,
    pub scrollbar: u32,
    pub code_bg: u32,
    pub toggle_off: u32,
    pub toggle_knob: u32,
    pub paper: u32,
    pub ink: u32,
    pub ink_secondary: u32,
    pub paper_grid: u32,
}

pub const DARK: Palette = Palette {
    bg_base: 0x080B10,
    bg_chrome: 0x0C1118,
    bg_panel: 0x0F1620,
    bg_input: 0x0A1018,
    bg_elevated: 0x18222F,
    bg_popover: 0x151F2C,
    bg_card: 0x131C28,
    bg_workspace: 0x090D14,
    bg_cell: 0x0C121B,
    bg_row_header: 0x080D13,
    bg_column_header: 0x0C1118,
    bg_selection_row: 0x123330,
    bg_selection_tint: 0x122B2B,
    bg_hover: 0x162231,
    bg_selected_cell: 0x143D38,
    border_subtle: 0x1C2837,
    border_strong: 0x2B3B50,
    text_primary: 0xE9EFF6,
    text_secondary: 0x95A5B9,
    text_tertiary: 0x607289,
    text_muted: 0x3F5065,
    accent: 0x46DCC7,
    accent_text: 0x60E9D6,
    accent_soft: 0x0F302E,
    accent_border: 0x1E5F58,
    on_accent: 0x032320,
    amber: 0xF5B455,
    amber_soft: 0x33260F,
    danger: 0xF07178,
    danger_soft: 0x3A1A20,
    violet: 0xA99BFF,
    violet_soft: 0x231F3E,
    success: 0x63D9A0,
    success_soft: 0x12302A,
    canvas_bg: 0x090D14,
    grid_minor: 0x101924,
    grid_major: 0x172331,
    scrollbar: 0x223247,
    code_bg: 0x0A1018,
    toggle_off: 0x2B3B50,
    toggle_knob: 0xF8FBFC,
    paper: 0xFCFCF8,
    ink: 0x18222F,
    ink_secondary: 0x4C5B6D,
    paper_grid: 0xDCE4ED,
};

pub const LIGHT: Palette = Palette {
    bg_base: 0xE8EDF3,
    bg_chrome: 0xF7F9FC,
    bg_panel: 0xFFFFFF,
    bg_input: 0xFFFFFF,
    bg_elevated: 0xFFFFFF,
    bg_popover: 0xFFFFFF,
    bg_card: 0xF3F6FA,
    bg_workspace: 0xE8EDF3,
    bg_cell: 0xFFFFFF,
    bg_row_header: 0xF3F6FA,
    bg_column_header: 0xF7F9FC,
    bg_selection_row: 0xD9F0EC,
    bg_selection_tint: 0xE6F6F3,
    bg_hover: 0xEDF2F7,
    bg_selected_cell: 0xD9F0EC,
    border_subtle: 0xDCE4ED,
    border_strong: 0xC4D0DE,
    text_primary: 0x152033,
    text_secondary: 0x52627A,
    text_tertiary: 0x7A899D,
    text_muted: 0xA6B3C3,
    accent: 0x0E9F8F,
    accent_text: 0x0B8579,
    accent_soft: 0xE1F5F1,
    accent_border: 0x9ADBD2,
    on_accent: 0xFFFFFF,
    amber: 0xB36B08,
    amber_soft: 0xFBF0DC,
    danger: 0xC43B47,
    danger_soft: 0xFBE7E8,
    violet: 0x6353D6,
    violet_soft: 0xEDEAFB,
    success: 0x1C8A5A,
    success_soft: 0xE2F4EB,
    canvas_bg: 0xE7ECF3,
    grid_minor: 0xDCE4EE,
    grid_major: 0xCFD9E6,
    scrollbar: 0xC2CEDC,
    code_bg: 0xF3F6FA,
    toggle_off: 0xC4D0DE,
    toggle_knob: 0xFFFFFF,
    paper: 0xFFFFFF,
    ink: 0x18222F,
    ink_secondary: 0x4C5B6D,
    paper_grid: 0xE3E9F0,
};

pub const HIGH_DARK: Palette = Palette {
    bg_base: 0x000000,
    bg_chrome: 0x05070A,
    bg_panel: 0x0A0F16,
    bg_input: 0x000000,
    bg_elevated: 0x101923,
    bg_popover: 0x0A0F16,
    bg_card: 0x0C131C,
    bg_workspace: 0x000000,
    bg_cell: 0x000000,
    bg_row_header: 0x05070A,
    bg_column_header: 0x05070A,
    bg_selection_row: 0x0A4A43,
    bg_selection_tint: 0x0A3833,
    bg_hover: 0x142838,
    bg_selected_cell: 0x0D5A51,
    border_subtle: 0x4C6480,
    border_strong: 0x88A6C8,
    text_primary: 0xFFFFFF,
    text_secondary: 0xDCE8F5,
    text_tertiary: 0xBDD0E4,
    text_muted: 0x94AEC8,
    accent: 0x7BFFE8,
    accent_text: 0x9CFFF0,
    accent_soft: 0x0E4E48,
    accent_border: 0x4FD8C4,
    on_accent: 0x001814,
    amber: 0xFFD27A,
    amber_soft: 0x4A3510,
    danger: 0xFF9AA0,
    danger_soft: 0x551A22,
    violet: 0xCFC4FF,
    violet_soft: 0x352B63,
    success: 0x8BFFC4,
    success_soft: 0x124B33,
    canvas_bg: 0x000000,
    grid_minor: 0x1E2B3C,
    grid_major: 0x334A63,
    scrollbar: 0x6A85A3,
    code_bg: 0x000000,
    toggle_off: 0x4C6480,
    toggle_knob: 0xFFFFFF,
    paper: 0xFFFFFF,
    ink: 0x000000,
    ink_secondary: 0x1E2A3A,
    paper_grid: 0xAAB8C8,
};

pub const HIGH_LIGHT: Palette = Palette {
    bg_base: 0xFFFFFF,
    bg_chrome: 0xFFFFFF,
    bg_panel: 0xFFFFFF,
    bg_input: 0xFFFFFF,
    bg_elevated: 0xFFFFFF,
    bg_popover: 0xFFFFFF,
    bg_card: 0xF5F5F5,
    bg_workspace: 0xFFFFFF,
    bg_cell: 0xFFFFFF,
    bg_row_header: 0xF0F0F0,
    bg_column_header: 0xF0F0F0,
    bg_selection_row: 0xB8E8E0,
    bg_selection_tint: 0xD6F4EF,
    bg_hover: 0xE8EEF5,
    bg_selected_cell: 0xA8E0D8,
    border_subtle: 0x5C6B7C,
    border_strong: 0x111111,
    text_primary: 0x000000,
    text_secondary: 0x1E2834,
    text_tertiary: 0x303C4C,
    text_muted: 0x445264,
    accent: 0x005F58,
    accent_text: 0x004D48,
    accent_soft: 0xC9F2EB,
    accent_border: 0x005F58,
    on_accent: 0xFFFFFF,
    amber: 0x6E3F00,
    amber_soft: 0xFFE9C2,
    danger: 0x9B0010,
    danger_soft: 0xFFD6DA,
    violet: 0x3A2AA8,
    violet_soft: 0xE4DFFF,
    success: 0x005C33,
    success_soft: 0xC8F3DD,
    canvas_bg: 0xFFFFFF,
    grid_minor: 0xB8C2CC,
    grid_major: 0x7A8898,
    scrollbar: 0x4C5A6A,
    code_bg: 0xF5F5F5,
    toggle_off: 0x5C6B7C,
    toggle_knob: 0xFFFFFF,
    paper: 0xFFFFFF,
    ink: 0x000000,
    ink_secondary: 0x1E2834,
    paper_grid: 0x8A97A6,
};

/// Publication paper + data roles are identical in dark and light chrome.
pub mod paper {
    pub const PAPER: u32 = 0xFCFCF8;
    pub const INK: u32 = 0x18222F;
    pub const INK_SECONDARY: u32 = 0x4C5B6D;
    pub const GRID: u32 = 0xDCE4ED;
    pub const DATA_SIGNAL: u32 = 0x0C8C93;
    pub const DATA_REFERENCE: u32 = 0xD8524F;
    pub const DATA_FIT: u32 = 0x6B5BE0;
    pub const DATA_PEAK: u32 = 0xF5B455;
    pub const SERIES: [u32; 8] = [
        0x0C8C93, 0xD8524F, 0x6B5BE0, 0xF5B455, 0x4FA6D9, 0xC77DBA, 0x7AB87A, 0x8B95A7,
    ];
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Theme {
    pub light: bool,
}

impl Theme {
    pub const fn dark() -> Self {
        Self { light: false }
    }

    pub const fn light() -> Self {
        Self { light: true }
    }

    pub const fn new(light: bool) -> Self {
        Self { light }
    }

    pub fn p(&self) -> &'static Palette {
        match (self.light, high_contrast()) {
            (false, true) => &HIGH_DARK,
            (true, true) => &HIGH_LIGHT,
            (false, false) => &DARK,
            (true, false) => &LIGHT,
        }
    }

    pub fn bg_base(&self) -> Rgba {
        rgb(self.p().bg_base)
    }
    pub fn bg_chrome(&self) -> Rgba {
        rgb(self.p().bg_chrome)
    }
    pub fn bg_panel(&self) -> Rgba {
        rgb(self.p().bg_panel)
    }
    pub fn bg_input(&self) -> Rgba {
        rgb(self.p().bg_input)
    }
    pub fn bg_elevated(&self) -> Rgba {
        rgb(self.p().bg_elevated)
    }
    pub fn bg_popover(&self) -> Rgba {
        rgb(self.p().bg_popover)
    }
    pub fn bg_card(&self) -> Rgba {
        rgb(self.p().bg_card)
    }
    pub fn bg_workspace(&self) -> Rgba {
        rgb(self.p().bg_workspace)
    }
    pub fn bg_cell(&self) -> Rgba {
        rgb(self.p().bg_cell)
    }
    pub fn bg_row_header(&self) -> Rgba {
        rgb(self.p().bg_row_header)
    }
    pub fn bg_column_header(&self) -> Rgba {
        rgb(self.p().bg_column_header)
    }
    pub fn bg_selection_row(&self) -> Rgba {
        rgb(self.p().bg_selection_row)
    }
    pub fn bg_selection_tint(&self) -> Rgba {
        rgb(self.p().bg_selection_tint)
    }
    pub fn bg_hover(&self) -> Rgba {
        rgb(self.p().bg_hover)
    }
    pub fn bg_selected_cell(&self) -> Rgba {
        rgb(self.p().bg_selected_cell)
    }
    pub fn border_subtle(&self) -> Rgba {
        rgb(self.p().border_subtle)
    }
    pub fn border_strong(&self) -> Rgba {
        rgb(self.p().border_strong)
    }
    pub fn text_primary(&self) -> Rgba {
        rgb(self.p().text_primary)
    }
    pub fn text_secondary(&self) -> Rgba {
        rgb(self.p().text_secondary)
    }
    pub fn text_tertiary(&self) -> Rgba {
        rgb(self.p().text_tertiary)
    }
    pub fn text_muted(&self) -> Rgba {
        rgb(self.p().text_muted)
    }
    pub fn accent(&self) -> Rgba {
        rgb(self.p().accent)
    }
    pub fn accent_text(&self) -> Rgba {
        rgb(self.p().accent_text)
    }
    pub fn accent_soft(&self) -> Rgba {
        rgb(self.p().accent_soft)
    }
    pub fn accent_border(&self) -> Rgba {
        rgb(self.p().accent_border)
    }
    pub fn on_accent(&self) -> Rgba {
        rgb(self.p().on_accent)
    }
    pub fn amber(&self) -> Rgba {
        rgb(self.p().amber)
    }
    pub fn amber_soft(&self) -> Rgba {
        rgb(self.p().amber_soft)
    }
    pub fn danger(&self) -> Rgba {
        rgb(self.p().danger)
    }
    pub fn danger_soft(&self) -> Rgba {
        rgb(self.p().danger_soft)
    }
    pub fn violet(&self) -> Rgba {
        rgb(self.p().violet)
    }
    pub fn violet_soft(&self) -> Rgba {
        rgb(self.p().violet_soft)
    }
    pub fn success(&self) -> Rgba {
        rgb(self.p().success)
    }
    pub fn success_soft(&self) -> Rgba {
        rgb(self.p().success_soft)
    }
    pub fn canvas_bg(&self) -> Rgba {
        rgb(self.p().canvas_bg)
    }
    pub fn grid_minor(&self) -> Rgba {
        rgb(self.p().grid_minor)
    }
    pub fn grid_major(&self) -> Rgba {
        rgb(self.p().grid_major)
    }
    pub fn scrollbar(&self) -> Rgba {
        rgb(self.p().scrollbar)
    }
    pub fn code_bg(&self) -> Rgba {
        rgb(self.p().code_bg)
    }
    pub fn toggle_off(&self) -> Rgba {
        rgb(self.p().toggle_off)
    }
    pub fn toggle_knob(&self) -> Rgba {
        rgb(self.p().toggle_knob)
    }
    pub fn paper(&self) -> Rgba {
        rgb(self.p().paper)
    }
    pub fn ink(&self) -> Rgba {
        rgb(self.p().ink)
    }
    pub fn ink_secondary(&self) -> Rgba {
        rgb(self.p().ink_secondary)
    }
    pub fn paper_grid(&self) -> Rgba {
        rgb(self.p().paper_grid)
    }
}

pub fn c(hex: u32) -> Rgba {
    rgb(hex)
}

pub fn weight(w: f32) -> FontWeight {
    FontWeight(w)
}

/// Simulate the design's tracked uppercase micro-labels (9–9.5 px, 0.11 em
/// letter spacing) which GPUI's default text styling does not expose.
pub fn tracked(text: &str) -> String {
    text.chars()
        .flat_map(|ch| [ch, '\u{200A}'])
        .collect::<String>()
        .trim_end()
        .to_string()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::Mutex;

    static ZOOM_TEST_LOCK: Mutex<()> = Mutex::new(());

    struct ZoomRestore;

    impl Drop for ZoomRestore {
        fn drop(&mut self) {
            UI_ZOOM_PERCENT.store(100, Ordering::Relaxed);
        }
    }

    #[test]
    fn high_contrast_palette_and_reduced_motion_toggle() {
        let _guard = ZOOM_TEST_LOCK.lock().unwrap_or_else(|e| e.into_inner());
        set_high_contrast(false);
        set_reduced_motion(false);
        assert_eq!(Theme::dark().p().bg_base, DARK.bg_base);
        set_high_contrast(true);
        assert!(high_contrast());
        assert_eq!(Theme::dark().p().bg_base, HIGH_DARK.bg_base);
        assert_eq!(Theme::light().p().bg_base, HIGH_LIGHT.bg_base);
        assert_ne!(Theme::dark().p().border_subtle, DARK.border_subtle);
        set_reduced_motion(true);
        assert!(reduced_motion());
        set_high_contrast(false);
        set_reduced_motion(false);
        assert!(!high_contrast() && !reduced_motion());
    }

    #[test]
    fn theme_dark_and_light_expose_expected_palettes() {
        assert_eq!(Theme::dark(), Theme { light: false });
        assert_eq!(Theme::light(), Theme { light: true });
        assert_eq!(Theme::new(true), Theme::light());
        assert_eq!(Theme::new(false), Theme::dark());
        assert_eq!(Theme::dark().p().accent, DARK.accent);
        assert_eq!(Theme::dark().p().paper_grid, DARK.paper_grid);
        assert_eq!(Theme::light().p().accent, LIGHT.accent);
        assert_eq!(Theme::light().p().paper_grid, LIGHT.paper_grid);

        for (theme, palette) in [(Theme::dark(), &DARK), (Theme::light(), &LIGHT)] {
            assert_eq!(theme.bg_base(), rgb(palette.bg_base));
            assert_eq!(theme.bg_chrome(), rgb(palette.bg_chrome));
            assert_eq!(theme.bg_panel(), rgb(palette.bg_panel));
            assert_eq!(theme.bg_input(), rgb(palette.bg_input));
            assert_eq!(theme.bg_elevated(), rgb(palette.bg_elevated));
            assert_eq!(theme.bg_popover(), rgb(palette.bg_popover));
            assert_eq!(theme.bg_card(), rgb(palette.bg_card));
            assert_eq!(theme.bg_workspace(), rgb(palette.bg_workspace));
            assert_eq!(theme.bg_cell(), rgb(palette.bg_cell));
            assert_eq!(theme.bg_row_header(), rgb(palette.bg_row_header));
            assert_eq!(theme.bg_column_header(), rgb(palette.bg_column_header));
            assert_eq!(theme.bg_selection_row(), rgb(palette.bg_selection_row));
            assert_eq!(theme.bg_selection_tint(), rgb(palette.bg_selection_tint));
            assert_eq!(theme.bg_hover(), rgb(palette.bg_hover));
            assert_eq!(theme.bg_selected_cell(), rgb(palette.bg_selected_cell));
            assert_eq!(theme.border_subtle(), rgb(palette.border_subtle));
            assert_eq!(theme.border_strong(), rgb(palette.border_strong));
            assert_eq!(theme.text_primary(), rgb(palette.text_primary));
            assert_eq!(theme.text_secondary(), rgb(palette.text_secondary));
            assert_eq!(theme.text_tertiary(), rgb(palette.text_tertiary));
            assert_eq!(theme.text_muted(), rgb(palette.text_muted));
            assert_eq!(theme.accent(), rgb(palette.accent));
            assert_eq!(theme.accent_text(), rgb(palette.accent_text));
            assert_eq!(theme.accent_soft(), rgb(palette.accent_soft));
            assert_eq!(theme.accent_border(), rgb(palette.accent_border));
            assert_eq!(theme.on_accent(), rgb(palette.on_accent));
            assert_eq!(theme.amber(), rgb(palette.amber));
            assert_eq!(theme.amber_soft(), rgb(palette.amber_soft));
            assert_eq!(theme.danger(), rgb(palette.danger));
            assert_eq!(theme.danger_soft(), rgb(palette.danger_soft));
            assert_eq!(theme.violet(), rgb(palette.violet));
            assert_eq!(theme.violet_soft(), rgb(palette.violet_soft));
            assert_eq!(theme.success(), rgb(palette.success));
            assert_eq!(theme.success_soft(), rgb(palette.success_soft));
            assert_eq!(theme.canvas_bg(), rgb(palette.canvas_bg));
            assert_eq!(theme.grid_minor(), rgb(palette.grid_minor));
            assert_eq!(theme.grid_major(), rgb(palette.grid_major));
            assert_eq!(theme.scrollbar(), rgb(palette.scrollbar));
            assert_eq!(theme.code_bg(), rgb(palette.code_bg));
            assert_eq!(theme.toggle_off(), rgb(palette.toggle_off));
            assert_eq!(theme.toggle_knob(), rgb(palette.toggle_knob));
            assert_eq!(theme.paper(), rgb(palette.paper));
            assert_eq!(theme.ink(), rgb(palette.ink));
            assert_eq!(theme.ink_secondary(), rgb(palette.ink_secondary));
            assert_eq!(theme.paper_grid(), rgb(palette.paper_grid));
        }

        let dark = Theme::dark();
        let light = Theme::light();
        assert_ne!(dark.bg_base(), light.bg_base());
        assert_ne!(dark.bg_panel(), light.bg_panel());
        assert_ne!(dark.text_primary(), light.text_primary());
        assert_ne!(dark.accent(), light.accent());
        assert_ne!(dark.violet(), light.violet());
        assert_ne!(dark.bg_base(), dark.text_primary());
        assert_ne!(light.bg_base(), light.text_primary());
    }

    #[test]
    fn paper_palette_and_series_roles_are_shared_and_distinct() {
        assert_eq!(paper::PAPER, 0xFCFCF8);
        assert_eq!(paper::INK, 0x18222F);
        assert_eq!(paper::INK_SECONDARY, 0x4C5B6D);
        assert_eq!(paper::GRID, 0xDCE4ED);
        assert_eq!(paper::DATA_SIGNAL, 0x0C8C93);
        assert_eq!(paper::DATA_REFERENCE, 0xD8524F);
        assert_eq!(paper::DATA_FIT, 0x6B5BE0);
        assert_eq!(paper::DATA_PEAK, 0xF5B455);
        assert_eq!(paper::SERIES.len(), 8);
        let mut unique = paper::SERIES.to_vec();
        unique.sort_unstable();
        unique.dedup();
        assert_eq!(unique.len(), paper::SERIES.len());
        assert_eq!(paper::SERIES[0], paper::DATA_SIGNAL);
        assert_eq!(paper::SERIES[1], paper::DATA_REFERENCE);
        assert_eq!(paper::SERIES[2], paper::DATA_FIT);
    }

    #[test]
    fn ui_zoom_clamps_scales_px_and_restores_default() {
        let _guard = ZOOM_TEST_LOCK.lock().unwrap();
        let _restore = ZoomRestore;
        assert_eq!(ui_zoom_percent(), 100);
        assert_eq!(ui_scale(), 1.0);
        assert_eq!(px(10.0), gpui::px(10.0));

        set_ui_zoom_percent(150);
        assert_eq!(ui_zoom_percent(), 150);
        assert_eq!(ui_scale(), 1.5);
        assert_eq!(px(10.0), gpui::px(15.0));
        assert_eq!(px(-4.0), gpui::px(-6.0));

        set_ui_zoom_percent(201);
        assert_eq!(ui_zoom_percent(), UI_ZOOM_MAX);
        assert_eq!(ui_scale(), 2.0);
        assert_eq!(px(10.0), gpui::px(20.0));

        set_ui_zoom_percent(1);
        assert_eq!(ui_zoom_percent(), UI_ZOOM_MIN);
        assert_eq!(ui_scale(), 0.5);
        assert_eq!(px(10.0), gpui::px(5.0));

        set_ui_zoom_percent(50);
        assert_eq!(ui_zoom_percent(), 50);
        set_ui_zoom_percent(100);
        assert_eq!(ui_scale(), 1.0);
    }

    #[test]
    fn shell_metrics_radii_and_fonts_are_stable_design_tokens() {
        assert_eq!(FONT_SANS, "Inter");
        assert_eq!(FONT_MONO, "JetBrains Mono");
        assert_eq!(MENU_BAR, 40.0);
        assert_eq!(TOOLBAR, 46.0);
        assert_eq!(STATUS_BAR, 26.0);
        assert_eq!(NAV, 216.0);
        assert_eq!(INSPECTOR, 308.0);
        assert_eq!(INSPECTOR_RAIL, 42.0);
        assert_eq!(CANVAS_TAB_BAR, 36.0);
        assert_eq!(SHEET_TAB_BAR, 32.0);
        assert_eq!(DIALOG, 684.0);
        assert_eq!(RADIUS_XS, 4.0);
        assert_eq!(RADIUS_SM, 6.0);
        assert_eq!(RADIUS_MD, 8.0);
        assert_eq!(RADIUS_LG, 10.0);
        assert_eq!(RADIUS_XL, 14.0);
        assert_eq!(UI_ZOOM_MIN, 50);
        assert_eq!(UI_ZOOM_MAX, 200);
        assert_eq!(c(0x112233), rgb(0x112233));
        assert_eq!(weight(600.0), FontWeight(600.0));
    }

    #[test]
    fn tracked_simulates_letter_spacing_without_trailing_space() {
        assert_eq!(tracked(""), "");
        assert_eq!(tracked("A"), "A");
        assert_eq!(tracked("AB"), "A\u{200A}B");
        assert_eq!(
            tracked("DETECT"),
            "D\u{200A}E\u{200A}T\u{200A}E\u{200A}C\u{200A}T"
        );
        let tracked_text = tracked("PEAKS");
        assert_eq!(tracked_text.chars().count(), 9);
        assert!(!tracked_text.ends_with('\u{200A}'));
        assert!(tracked_text.contains('\u{200A}'));
    }
}
