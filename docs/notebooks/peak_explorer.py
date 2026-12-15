import marimo

__generated_with = "0.25.2"
app = marimo.App(width="medium")


@app.cell
def _():
    import marimo as mo

    return (mo,)


@app.cell
def _():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from scipy.signal import find_peaks

    return find_peaks, np, plt


@app.cell
def _(mo):
    separation = mo.ui.slider(1.0, 4.5, value=2.6, step=0.1, label="Separation")
    width = mo.ui.slider(0.25, 1.2, value=0.55, step=0.05, label="Peak width")
    noise = mo.ui.slider(0.0, 0.15, value=0.02, step=0.005, label="Noise")
    controls = mo.vstack([separation, width, noise])
    controls
    return noise, separation, width


@app.cell
def _(noise, np, separation, width):
    rng = np.random.default_rng(7)
    x = np.linspace(-8.0, 8.0, 800)
    centre = 0.5 * separation.value
    y = (
        1.8 * np.exp(-((x + centre) ** 2) / (2.0 * width.value**2))
        + 1.3 * np.exp(-((x - centre) ** 2) / (2.0 * width.value**2))
        + 0.25
        + rng.normal(0.0, noise.value, x.size)
    )
    return x, y


@app.cell
def _(find_peaks, x, y):
    indices, _properties = find_peaks(y, prominence=0.25)
    peak_x = x[indices]
    peak_y = y[indices]
    return peak_x, peak_y


@app.cell
def _(peak_x, peak_y, plt, x, y):
    fig, ax = plt.subplots(figsize=(7, 3.8))
    ax.plot(x, y, color="#1f77b4", linewidth=1.8, label="spectrum")
    ax.plot(
        peak_x,
        peak_y,
        linestyle="none",
        marker="o",
        markersize=7,
        markerfacecolor="#d62728",
        markeredgecolor="white",
        label="detected peaks",
    )
    ax.set_xlabel("x")
    ax.set_ylabel("intensity (a.u.)")
    ax.set_title("Peak detection")
    ax.grid(True, alpha=0.25)
    ax.legend(loc="upper right")
    fig
    return (fig,)


@app.cell
def _(mo, peak_x, peak_y):
    if len(peak_x) == 0:
        table = "No peaks above the prominence threshold."
    else:
        rows = "\n".join(
            f"| {position:.3f} | {height:.3f} |"
            for position, height in zip(peak_x, peak_y, strict=True)
        )
        table = "| Position | Height |\n| --- | --- |\n" + rows
    summary = mo.md("### Detected peaks\n\n" + table)
    summary
    return (summary,)


if __name__ == "__main__":
    app.run()
