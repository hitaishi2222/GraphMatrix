# Interactive notebooks

These marimo notebooks let you change parameters and watch the figure update.
The site embeds static HTML exports built from the notebook source in
`docs/notebooks/`. To run a notebook locally with live reactivity:

```bash
pip install -e ".[docs]"
marimo edit docs/notebooks/signal_explorer.py
```

The notebooks use NumPy, SciPy, and matplotlib only. They do not import the
native GPUI frontend or `graphmatrix.bridge`, so the same source remains usable
for a browser WASM export later.

## Signal explorer

Change amplitude, frequency, phase, and sample count. The notebook recomputes the
signal and a summary table from the current widget values.

<iframe class="gm-iframe" src="notebooks/signal_explorer.html" title="Signal explorer marimo notebook" loading="lazy"></iframe>

<p><a href="notebooks/signal_explorer.py" download>Download signal_explorer.py</a></p>

## Peak explorer

Change peak separation, peak width, and noise. The notebook recomputes the
spectrum, detects peaks, and shows the detected peak positions and areas.

<iframe class="gm-iframe" src="notebooks/peak_explorer.html" title="Peak explorer marimo notebook" loading="lazy"></iframe>

<p><a href="notebooks/peak_explorer.py" download>Download peak_explorer.py</a></p>
