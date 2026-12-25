//! Custom GPUI widgets for the Precision Instrument shell.

use gpui::{
    Div, FontWeight, Hsla, InteractiveElement, IntoElement, ParentElement, SharedString, Stateful,
    Styled, Svg, div, px, svg,
};

use crate::tokens::{FONT_MONO, FONT_SANS, Theme, c, tracked};

pub fn sans(text: impl Into<SharedString>, size: f32, weight: f32, color: impl Into<Hsla>) -> Div {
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

pub fn icon(name: &'static str, size: f32, color: impl Into<Hsla>) -> Svg {
    svg()
        .path(SharedString::from(format!("icons/{name}.svg")))
        .size(px(size))
        .text_color(color.into())
        .flex_none()
}

pub fn vline(height: f32, color: impl Into<Hsla>) -> Div {
    div().w(px(1.0)).h(px(height)).bg(color.into()).flex_none()
}

pub fn hline(width: f32, color: impl Into<Hsla>) -> Div {
    div().h(px(1.0)).w(px(width)).bg(color.into()).flex_none()
}

pub fn dot(size: f32, color: impl Into<Hsla>) -> Div {
    div()
        .size(px(size))
        .rounded_full()
        .bg(color.into())
        .flex_none()
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum BadgeTone {
    Neutral,
    Accent,
    Amber,
    Violet,
    Danger,
}

pub fn badge(label: impl Into<SharedString>, tone: BadgeTone, th: Theme, height: f32) -> Div {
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

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum ButtonKind {
    Ghost,
    Active,
    Filled,
    Outline,
    Danger,
}

/// Toolbar / action button. Chain `.on_click(...)` on the returned element.
pub fn button(
    id: impl Into<SharedString>,
    label: impl Into<SharedString>,
    icon_name: Option<&'static str>,
    kind: ButtonKind,
    th: Theme,
) -> Stateful<Div> {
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
    let label: SharedString = label.into();
    let id: SharedString = id.into();
    let hover_bg = if matches!(kind, ButtonKind::Ghost | ButtonKind::Outline) {
        th.bg_hover()
    } else {
        bg.unwrap_or_else(|| th.bg_hover())
    };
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

/// Lazily-built version (dynamic string label) used inside loops.
pub fn button_owned(
    id: impl Into<SharedString>,
    label: impl Into<SharedString>,
    icon_name: Option<&'static str>,
    kind: ButtonKind,
    th: Theme,
) -> Stateful<Div> {
    button(id, label, icon_name, kind, th)
}

pub fn icon_button(
    id: impl Into<SharedString>,
    name: &'static str,
    size: f32,
    th: Theme,
) -> Stateful<Div> {
    let id: SharedString = id.into();
    div()
        .id(id)
        .flex()
        .items_center()
        .justify_center()
        .size(px(size))
        .rounded(px(6.0))
        .flex_none()
        .cursor_pointer()
        .hover(move |s| s.bg(th.bg_hover()))
        .child(icon(name, 15.0, th.text_tertiary()))
}

/// Static filled input box containing text.
pub fn input_box(text: impl Into<SharedString>, th: Theme, focused: bool, mono_font: bool) -> Div {
    let border = if focused {
        th.accent()
    } else {
        th.border_subtle()
    };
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
    el.child(text.into())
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

/// Inspector form row: 66 px label + flexible control.
pub fn form_row<'a>(label: impl Into<SharedString>, control: impl IntoElement, th: Theme) -> Div {
    div()
        .h(px(28.0))
        .w_full()
        .flex()
        .flex_row()
        .items_center()
        .child(
            div()
                .w(px(74.0))
                .flex_none()
                .font_family(FONT_SANS)
                .text_size(px(11.0))
                .line_height(px(13.0))
                .text_color(th.text_secondary())
                .child(label.into()),
        )
        .child(div().flex_1().min_w(px(0.0)).child(control))
}

/// Small pill toggle (26 × 15) matching the design.
pub fn toggle(on: bool, th: Theme) -> Div {
    let bg = if on { th.accent() } else { th.toggle_off() };
    let knob = th.toggle_knob();
    let left = if on { px(13.0) } else { px(2.0) };
    div()
        .w(px(26.0))
        .h(px(15.0))
        .relative()
        .rounded(px(8.0))
        .bg(bg)
        .flex_none()
        .child(
            div()
                .absolute()
                .left(left)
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
        .child(icon(
            if open {
                "chevron-down"
            } else {
                "chevron-right"
            },
            13.0,
            th.text_tertiary(),
        ))
}

pub fn swatch(hex: u32) -> Div {
    div()
        .size(px(14.0))
        .rounded(px(3.0))
        .bg(c(hex))
        .border_1()
        .border_color(c(0x3A4A60))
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
