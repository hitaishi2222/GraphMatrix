# ISSUES — open fixes

## 1. [Medium] Figure grid view should maximize figure visibility with no obstruction

**Area:** Figure workspace / Grid and multi-panel layouts / README screenshots

**Observed**
- In the current 0.1.0 Figure workspace, the paper (180 × 120 mm) occupies only
  the central portion of the canvas while the left workspace/project sidebar,
  top menu/toolbars, right Properties inspector, canvas background grid, and
  large empty page margins stay visible around it.
- With a 2 × 2 Grid layout (and Stack / X-Twin layouts), panels, axis labels,
  legends and reference-line labels are cramped by the accumulated chrome:
  labels such as `peak 2` or `zero volts` can sit close to curves/legends, and
  the plotted data cannot use the full window width/height.
- The dark canvas grid and centered paper frame are visible while reading a
  figure, which adds visual obstruction in screenshots and day-to-day viewing.

**Expected**
- Add a **Maximize / Zen figure** mode (and/or a **Fit paper to workspace**
  action) that:
  1. hides or collapses the workspace sidebar, project tree, Properties
     inspector, canvas background grid, paper-frame labels and unnecessary
     toolbars, leaving the figure as the dominant element;
  2. scales the paper to fill the available canvas while preserving aspect
     ratio and crisp text/vector rendering;
  3. keeps a minimal, discoverable exit control and restores the previous
     panels, zoom and pan when leaving; expose a shortcut (for example F11 or
     Ctrl+Shift+M) and a toolbar/command-palette entry;
  4. avoids label collisions in tight multi-panel layouts (auto-place or
     constrain reference-line/annotation labels, keep legends clear of data
     and secondary axis ticks).
- Verify at 1500 × 950 / 1600 × 970 and at 100% and 200% UI zoom with a 2 × 2
  Grid, Stack, Double-Y and X-Twin figure; add a screenshot/visual regression
  covering the maximized view.
