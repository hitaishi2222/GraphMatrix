//! Custom GPUI widgets for the Precision Instrument shell.

use std::time::Duration;

use gpui::{
    Animation, AnimationExt, Div, Entity, FontWeight, Hsla, InteractiveElement, IntoElement,
    ParentElement, Rgba, SharedString, Stateful, StatefulInteractiveElement, Styled, Svg, div, svg,
};

use crate::px;

use crate::tokens::{FONT_MONO, FONT_SANS, Theme, tracked};

pub use gpui_component::input::{InputEvent as TextInputEvent, InputState as TextInputState};

pub fn init_text_inputs(cx: &mut gpui::App) {
    gpui_component::init(cx);
}

/// Keep the gpui-component input theme in step with our design tokens.
pub fn sync_component_theme(th: Theme, cx: &mut gpui::App) {
    let g = gpui_component::theme::Theme::global_mut(cx);
    g.foreground = th.text_primary().into();
    g.muted_foreground = th.text_tertiary().into();
    g.background = th.bg_input().into();
    g.input = th.border_subtle().into();
    g.border = th.border_subtle().into();
    g.caret = th.text_primary().into();
    let mut selection: Hsla = th.accent().into();
    selection.a = 0.28;
    g.selection = selection;
    g.ring = th.accent().into();
    g.accent = th.accent().into();
    g.accent_foreground = th.accent_text().into();
    g.danger = th.danger().into();
    g.danger_foreground = th.danger().into();
}

pub fn active_input_height(font_size: f32) -> f32 {
    (font_size * 1.65).max(18.0)
}

pub fn input_border_color(focused: bool, th: Theme) -> Rgba {
    if focused {
        th.accent()
    } else {
        th.border_subtle()
    }
}

/// The real GPUI-component text input, stripped to fit inside our own field chrome.
pub fn active_input(
    state: &Entity<gpui_component::input::InputState>,
    th: Theme,
    mono: bool,
    font_size: f32,
) -> Stateful<Div> {
    div()
        .id(("active-input-shell", state.entity_id()))
        .flex()
        .items_center()
        .flex_1()
        .min_w(px(0.0))
        .h(px(active_input_height(font_size)))
        .on_click(|_, _, cx| cx.stop_propagation())
        .child(
            gpui_component::input::Input::new(state)
                .appearance(false)
                .bordered(false)
                .focus_bordered(false)
                .px(px(0.0))
                .py(px(0.0))
                .font_family(if mono { FONT_MONO } else { FONT_SANS })
                .text_size(px(font_size))
                .line_height(px(font_size * 1.35))
                .text_color(th.text_primary())
                .cursor(gpui::CursorStyle::IBeam),
        )
}

fn sans(text: impl Into<SharedString>, size: f32, weight: f32, color: impl Into<Hsla>) -> Div {
    div()
        .font_family(FONT_SANS)
        .text_size(px(size))
        .font_weight(FontWeight(weight))
        .line_height(px(size * 1.34))
        .text_color(color.into())
        .child(text.into())
}

pub fn one_line(
    text: impl Into<SharedString>,
    size: f32,
    weight: f32,
    color: impl Into<Hsla>,
) -> Div {
    sans(text, size, weight, color).whitespace_nowrap()
}

pub fn mono(text: impl Into<SharedString>, size: f32, weight: f32, color: impl Into<Hsla>) -> Div {
    div()
        .font_family(FONT_MONO)
        .text_size(px(size))
        .font_weight(FontWeight(weight))
        .line_height(px(size * 1.36))
        .text_color(color.into())
        .child(text.into())
}

pub fn micro(text: &str, color: impl Into<Hsla>) -> Div {
    div()
        .font_family(FONT_SANS)
        .text_size(px(9.5))
        .font_weight(FontWeight(700.0))
        .line_height(px(11.0))
        .text_color(color.into())
        .whitespace_nowrap()
        .child(tracked(text))
}

pub fn micro_small(text: &str, color: impl Into<Hsla>) -> Div {
    div()
        .font_family(FONT_SANS)
        .text_size(px(9.0))
        .font_weight(FontWeight(700.0))
        .line_height(px(11.0))
        .text_color(color.into())
        .whitespace_nowrap()
        .child(tracked(text))
}

pub fn icon_path(name: &str) -> SharedString {
    SharedString::from(format!("icons/{name}.svg"))
}

pub fn icon(name: &'static str, size: f32, color: impl Into<Hsla>) -> Svg {
    svg()
        .path(icon_path(name))
        .size(px(size))
        .text_color(color.into())
        .flex_none()
}

pub fn vline(height: f32, color: impl Into<Hsla>) -> Div {
    div().w(px(1.0)).h(px(height)).bg(color.into()).flex_none()
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum BadgeTone {
    Neutral,
    Accent,
    Amber,
    Violet,
    Danger,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct BadgeVisual {
    pub fg: Rgba,
    pub bg: Option<Rgba>,
    pub border: Option<Rgba>,
}

pub fn badge_visual(tone: BadgeTone, th: Theme) -> BadgeVisual {
    let (fg, bg, border) = match tone {
        BadgeTone::Neutral => (
            th.text_secondary(),
            Some(th.bg_elevated()),
            Some(th.border_subtle()),
        ),
        BadgeTone::Accent => (
            th.accent_text(),
            Some(th.accent_soft()),
            Some(th.accent_border()),
        ),
        BadgeTone::Amber => (th.amber(), Some(th.amber_soft()), None),
        BadgeTone::Violet => (th.violet(), Some(th.violet_soft()), None),
        BadgeTone::Danger => (th.danger(), Some(th.danger_soft()), Some(th.danger())),
    };
    BadgeVisual { fg, bg, border }
}

pub fn badge(label: impl Into<SharedString>, tone: BadgeTone, th: Theme, height: f32) -> Div {
    let BadgeVisual { fg, bg, border } = badge_visual(tone, th);
    let mut el = div()
        .h(px(height))
        .px(px(7.0))
        .flex()
        .flex_row()
        .items_center()
        .gap(px(4.0))
        .rounded(px(5.0))
        .font_family(FONT_SANS)
        .text_size(px(10.0))
        .font_weight(FontWeight(600.0))
        .line_height(px(12.0))
        .text_color(fg)
        .whitespace_nowrap()
        .child(label.into());
    if let Some(bg) = bg {
        el = el.bg(bg);
    }
    if let Some(border) = border {
        el = el.border_1().border_color(border);
    }
    el
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ButtonKind {
    Ghost,
    Active,
    Filled,
    Outline,
    Danger,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct ButtonVisual {
    pub fg: Rgba,
    pub bg: Option<Rgba>,
    pub border: Option<Rgba>,
    pub weight: f32,
    pub hover_bg: Rgba,
}

pub fn button_visual(kind: ButtonKind, th: Theme) -> ButtonVisual {
    let (fg, bg, border, weight) = match kind {
        ButtonKind::Ghost => (th.text_primary(), None, None, 500.0),
        ButtonKind::Active => (
            th.accent_text(),
            Some(th.accent_soft()),
            Some(th.accent_border()),
            600.0,
        ),
        ButtonKind::Filled => (th.on_accent(), Some(th.accent()), None, 600.0),
        ButtonKind::Outline => (th.text_primary(), None, Some(th.border_subtle()), 500.0),
        ButtonKind::Danger => (
            th.danger(),
            Some(th.danger_soft()),
            Some(th.danger()),
            500.0,
        ),
    };
    let hover_bg = if matches!(kind, ButtonKind::Ghost | ButtonKind::Outline) {
        th.bg_hover()
    } else {
        bg.unwrap_or_else(|| th.bg_hover())
    };
    ButtonVisual {
        fg,
        bg,
        border,
        weight,
        hover_bg,
    }
}

/// Toolbar / action button. Chain `.on_click(...)` on the returned element.
pub fn button(
    id: impl Into<SharedString>,
    label: impl Into<SharedString>,
    icon_name: Option<&'static str>,
    kind: ButtonKind,
    th: Theme,
) -> Stateful<Div> {
    let ButtonVisual {
        fg,
        bg,
        border,
        weight,
        hover_bg,
    } = button_visual(kind, th);
    let label: SharedString = label.into();
    let id: SharedString = id.into();
    let mut el = div()
        .id(id)
        .flex()
        .flex_row()
        .items_center()
        .h(px(28.0))
        .px(px(8.0))
        .gap(px(6.0))
        .rounded(px(6.0))
        .font_family(FONT_SANS)
        .text_size(px(11.5))
        .font_weight(FontWeight(weight))
        .line_height(px(14.0))
        .text_color(fg)
        .whitespace_nowrap()
        .cursor_pointer()
        .hover(move |s| s.bg(hover_bg));
    if let Some(bg) = bg {
        el = el.bg(bg);
    }
    if let Some(border) = border {
        el = el.border_1().border_color(border);
    }
    if let Some(name) = icon_name {
        el = el.child(icon(name, 14.0, fg));
    }
    el.child(label)
}

/// Blinking insertion caret for custom text inputs.
pub fn caret(id: &'static str, height: f32, th: Theme) -> impl IntoElement {
    let base = || {
        div()
            .w(px(1.5))
            .h(px(height))
            .flex_none()
            .rounded(px(0.75))
            .bg(th.text_primary())
    };
    if crate::reduced_motion() {
        return base().into_any_element();
    }
    base()
        .with_animation(
            SharedString::from(format!("caret-{id}")),
            Animation::new(Duration::from_secs(1))
                .repeat()
                .with_easing(|delta| if delta < 0.5 { 1.0 } else { 0.0 }),
            |el, delta| el.opacity(delta),
        )
        .into_any_element()
}

/// Filled input box containing text; appends a blinking caret when focused.
pub fn input_box(text: impl Into<SharedString>, th: Theme, focused: bool, mono_font: bool) -> Div {
    input_box_with_state(text, th, focused, mono_font, None)
}

pub fn input_box_with_state(
    text: impl Into<SharedString>,
    th: Theme,
    focused: bool,
    mono_font: bool,
    state: Option<&Entity<gpui_component::input::InputState>>,
) -> Div {
    let border = input_border_color(focused, th);
    let mut el = div()
        .h(px(28.0))
        .w_full()
        .px(px(8.0))
        .flex()
        .flex_row()
        .items_center()
        .rounded(px(6.0))
        .border_1()
        .border_color(border)
        .bg(th.bg_input())
        .text_size(px(11.5))
        .font_weight(FontWeight(400.0))
        .text_color(th.text_primary())
        .whitespace_nowrap()
        .overflow_hidden();
    if focused {
        el = el.border_2();
    }
    if mono_font {
        el = el.font_family(FONT_MONO).line_height(px(15.0));
    } else {
        el = el.font_family(FONT_SANS).line_height(px(14.0));
    }
    if focused {
        if let Some(state) = state {
            el = el.child(active_input(state, th, mono_font, 11.5));
        } else {
            el = el.child(text.into());
            el = el.child(caret("input", if mono_font { 15.0 } else { 14.0 }, th));
        }
    } else {
        el = el.child(text.into());
    }
    el
}

pub fn select_box(value: impl Into<SharedString>, th: Theme) -> Div {
    div()
        .h(px(28.0))
        .w_full()
        .pl(px(8.0))
        .pr(px(6.0))
        .flex()
        .flex_row()
        .items_center()
        .justify_between()
        .rounded(px(6.0))
        .border_1()
        .border_color(th.border_subtle())
        .bg(th.bg_input())
        .font_family(FONT_SANS)
        .text_size(px(11.5))
        .line_height(px(14.0))
        .text_color(th.text_primary())
        .whitespace_nowrap()
        .child(value.into())
        .child(icon("chevron-down", 13.0, th.text_tertiary()))
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct ToggleVisual {
    pub track: Rgba,
    pub knob: Rgba,
    pub knob_left: f32,
}

pub fn toggle_visual(on: bool, th: Theme) -> ToggleVisual {
    ToggleVisual {
        track: if on { th.accent() } else { th.toggle_off() },
        knob: th.toggle_knob(),
        knob_left: if on { 13.0 } else { 2.0 },
    }
}

/// Small pill toggle (26 × 15) matching the design.
pub fn toggle(on: bool, th: Theme) -> Div {
    let ToggleVisual {
        track,
        knob,
        knob_left,
    } = toggle_visual(on, th);
    div()
        .w(px(26.0))
        .h(px(15.0))
        .relative()
        .rounded(px(8.0))
        .bg(track)
        .flex_none()
        .child(
            div()
                .absolute()
                .left(px(knob_left))
                .top(px(2.0))
                .size(px(11.0))
                .rounded(px(6.0))
                .bg(knob),
        )
}

pub fn toggle_row(label: &'static str, on: bool, th: Theme) -> Div {
    div()
        .flex()
        .flex_row()
        .items_center()
        .gap(px(6.0))
        .h(px(16.0))
        .child(toggle(on, th))
        .child(
            div()
                .font_family(FONT_SANS)
                .text_size(px(10.5))
                .line_height(px(13.0))
                .text_color(th.text_secondary())
                .child(label),
        )
}

pub fn segmented(left: &'static str, right: &'static str, left_active: bool, th: Theme) -> Div {
    let active = |label: &'static str, on: bool| -> Div {
        let (fg, bg, weight) = if on {
            (th.accent_text(), Some(th.accent_soft()), 600.0)
        } else {
            (th.text_secondary(), None, 500.0)
        };
        let mut seg = div()
            .flex_1()
            .h(px(22.0))
            .flex()
            .items_center()
            .justify_center()
            .rounded(px(4.0))
            .font_family(FONT_SANS)
            .text_size(px(10.5))
            .font_weight(FontWeight(weight))
            .line_height(px(13.0))
            .text_color(fg)
            .child(label);
        if let Some(bg) = bg {
            seg = seg.bg(bg);
        }
        seg
    };
    div()
        .h(px(28.0))
        .w_full()
        .p(px(2.0))
        .flex()
        .flex_row()
        .items_center()
        .gap(px(2.0))
        .rounded(px(6.0))
        .border_1()
        .border_color(th.border_subtle())
        .bg(th.bg_input())
        .child(active(left, left_active))
        .child(active(right, !left_active))
}

/// Styled keycap hint, e.g. `Space`, `Scroll`, `F2`.
pub fn kbd(label: &'static str, th: Theme) -> Div {
    div()
        .px(px(5.0))
        .h(px(16.0))
        .flex()
        .items_center()
        .rounded(px(3.0))
        .border_1()
        .border_color(th.border_subtle())
        .bg(th.bg_input())
        .font_family(FONT_MONO)
        .text_size(px(9.0))
        .line_height(px(11.0))
        .text_color(th.text_tertiary())
        .child(label)
}

pub fn section_chevron(open: bool) -> &'static str {
    if open {
        "chevron-down"
    } else {
        "chevron-right"
    }
}

pub fn section_header(title: &'static str, open: bool, th: Theme) -> Div {
    div()
        .h(px(28.0))
        .w_full()
        .px(px(14.0))
        .flex()
        .flex_row()
        .items_center()
        .justify_between()
        .child(micro(title, th.text_secondary()))
        .child(icon(section_chevron(open), 13.0, th.text_tertiary()))
}

/// Callback type used by presentational workspace crates to report user
/// actions back to the application shell.
pub type ActionDispatch = std::rc::Rc<dyn Fn(&str, &mut gpui::Window, &mut gpui::App)>;

/// Build an `.on_click(...)` closure that forwards a static action string to
/// the shell's dispatcher.
pub fn click_action(
    dispatch: &ActionDispatch,
    action: impl Into<String>,
) -> impl Fn(&gpui::ClickEvent, &mut gpui::Window, &mut gpui::App) + 'static {
    let dispatch = dispatch.clone();
    let action = action.into();
    move |_event, window, cx| {
        dispatch(&action, window, cx);
        cx.stop_propagation();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::tokens::Theme;

    #[test]
    fn badge_visual_maps_each_tone_to_theme_roles_and_borders() {
        for th in [Theme::dark(), Theme::light()] {
            let neutral = badge_visual(BadgeTone::Neutral, th);
            assert_eq!(neutral.fg, th.text_secondary());
            assert_eq!(neutral.bg, Some(th.bg_elevated()));
            assert_eq!(neutral.border, Some(th.border_subtle()));

            let accent = badge_visual(BadgeTone::Accent, th);
            assert_eq!(accent.fg, th.accent_text());
            assert_eq!(accent.bg, Some(th.accent_soft()));
            assert_eq!(accent.border, Some(th.accent_border()));

            let amber = badge_visual(BadgeTone::Amber, th);
            assert_eq!(amber.fg, th.amber());
            assert_eq!(amber.bg, Some(th.amber_soft()));
            assert_eq!(amber.border, None);

            let violet = badge_visual(BadgeTone::Violet, th);
            assert_eq!(violet.fg, th.violet());
            assert_eq!(violet.bg, Some(th.violet_soft()));
            assert_eq!(violet.border, None);

            let danger = badge_visual(BadgeTone::Danger, th);
            assert_eq!(danger.fg, th.danger());
            assert_eq!(danger.bg, Some(th.danger_soft()));
            assert_eq!(danger.border, Some(th.danger()));
        }
        assert_ne!(
            badge_visual(BadgeTone::Accent, Theme::dark()),
            badge_visual(BadgeTone::Accent, Theme::light())
        );
    }

    #[test]
    fn button_visual_defines_kind_roles_weights_and_hover() {
        for th in [Theme::dark(), Theme::light()] {
            let ghost = button_visual(ButtonKind::Ghost, th);
            assert_eq!(ghost.fg, th.text_primary());
            assert_eq!(ghost.bg, None);
            assert_eq!(ghost.border, None);
            assert_eq!(ghost.weight, 500.0);
            assert_eq!(ghost.hover_bg, th.bg_hover());

            let active = button_visual(ButtonKind::Active, th);
            assert_eq!(active.fg, th.accent_text());
            assert_eq!(active.bg, Some(th.accent_soft()));
            assert_eq!(active.border, Some(th.accent_border()));
            assert_eq!(active.weight, 600.0);
            assert_eq!(active.hover_bg, th.accent_soft());

            let filled = button_visual(ButtonKind::Filled, th);
            assert_eq!(filled.fg, th.on_accent());
            assert_eq!(filled.bg, Some(th.accent()));
            assert_eq!(filled.border, None);
            assert_eq!(filled.weight, 600.0);
            assert_eq!(filled.hover_bg, th.accent());

            let outline = button_visual(ButtonKind::Outline, th);
            assert_eq!(outline.fg, th.text_primary());
            assert_eq!(outline.bg, None);
            assert_eq!(outline.border, Some(th.border_subtle()));
            assert_eq!(outline.weight, 500.0);
            assert_eq!(outline.hover_bg, th.bg_hover());

            let danger = button_visual(ButtonKind::Danger, th);
            assert_eq!(danger.fg, th.danger());
            assert_eq!(danger.bg, Some(th.danger_soft()));
            assert_eq!(danger.border, Some(th.danger()));
            assert_eq!(danger.weight, 500.0);
            assert_eq!(danger.hover_bg, th.danger_soft());
        }
    }

    #[test]
    fn toggle_visual_moves_knob_and_swaps_track_color() {
        for th in [Theme::dark(), Theme::light()] {
            let on = toggle_visual(true, th);
            assert_eq!(on.track, th.accent());
            assert_eq!(on.knob, th.toggle_knob());
            assert_eq!(on.knob_left, 13.0);

            let off = toggle_visual(false, th);
            assert_eq!(off.track, th.toggle_off());
            assert_eq!(off.knob, th.toggle_knob());
            assert_eq!(off.knob_left, 2.0);
            assert_ne!(on, off);
            assert!(on.track != on.knob);
        }
    }

    #[test]
    fn input_focus_helpers_highlight_focused_field_and_scale_height() {
        for th in [Theme::dark(), Theme::light()] {
            assert_eq!(input_border_color(true, th), th.accent());
            assert_eq!(input_border_color(false, th), th.border_subtle());
            assert_ne!(input_border_color(true, th), input_border_color(false, th));
        }
        assert_eq!(active_input_height(8.0), 18.0);
        assert_eq!(active_input_height(10.0), 18.0);
        assert!((active_input_height(20.0) - 33.0).abs() < 1e-4);
        assert!((active_input_height(11.5) - 18.975).abs() < 1e-4);
    }

    #[test]
    fn icon_paths_and_section_chevrons_are_stable() {
        assert_eq!(icon_path("waves").as_ref(), "icons/waves.svg");
        assert_eq!(icon_path("x").as_ref(), "icons/x.svg");
        assert_eq!(section_chevron(true), "chevron-down");
        assert_eq!(section_chevron(false), "chevron-right");
    }
}
