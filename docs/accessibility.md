# Accessibility and inclusive design baseline

GraphMatrix targets WCAG-style desktop accessibility for its native GPUI shell
and scientific figures. This page records the baseline implemented for 0.1.0
and the checks that guard it.

## Preferences and display

- **UI zoom:** 50–200% (`Preferences → UI zoom (%)`), applied to all chrome
  metrics via `gm_ui::tokens::px`.
- **High contrast:** `Preferences → High contrast` switches the dark/light
  palettes to `HIGH_DARK`/`HIGH_LIGHT` in `gm-ui`, raising text/background and
  border contrast while keeping publication paper colors unchanged.
- **Reduced motion:** `Preferences → Reduce motion` disables the blinking input
  caret animation (`gm_ui::reduced_motion`). Set it from preferences or via
  `prefs.set {"reduced_motion": true}`.
- **Colour-vision safe plots:** `Preferences → Colour-vision safe plots` selects
  the `plot-colorblind` Okabe-Ito palette. The palette is also available
  explicitly as a plot theme (`plot-colorblind`) and through
  `core.plot_themes.COLORBLIND_PALETTE`. Use distinct line styles/markers as
  well when serializing to grayscale print.
- **Theme contrast:** light/dark chrome, paper/ink roles and high-contrast
  palettes are covered by unit tests in `gm-ui/src/tokens.rs`.

## Keyboard and focus

- Menus, modal forms, pickers, inline editors, the command palette, worksheet
  navigation, and dialogs support Tab/Shift+Tab, Enter/Space, and Escape
  cancellation. Worksheet editing supports F2/Enter, arrow navigation, range
  selection, and copy/paste shortcuts.
- Monospace fields and IME-safe text input use the native GPUI text input
  component; composing text is not committed until the edit completes.
- Interactive elements expose visible focus borders through the shared input
  and button tokens. High-contrast mode strengthens those borders.
- Escape cancels running analysis requests (cooperative cancellation) as well
  as closing dialogs and cancelling inline edits.

## Non-colour selection and errors

- Selection is indicated by border/fill and ring overlays, not colour alone;
  errors use text/icon labels in addition to the danger palette.
- Analysis results expose table text and summary labels alongside the preview
  chart, and status/toast messages announce failures explicitly.

## Known gaps tracked for later releases

Full screen-reader/OS accessibility-tree integration, complete Tab traversal of
every custom canvas annotation handle, and automated contrast audits across all
OS DPI/theme combinations remain release follow-up work. Manual checks are
listed in `RELEASE_CHECKLIST.md`.
