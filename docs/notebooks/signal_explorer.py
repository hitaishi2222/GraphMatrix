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

    return np, plt


@app.cell
def _(mo):
    amplitude = mo.ui.slider(0.2, 2.0, value=1.0, step=0.1, label="Amplitude")
    frequency = mo.ui.slider(0.5, 4.0, value=1.5, step=0.1, label="Frequency (rad/s)")
    phase = mo.ui.slider(0.0, 6.28, value=0.0, step=0.1, label="Phase (rad)")
    samples = mo.ui.slider(50, 800, value=300, step=50, label="Samples")
    controls = mo.vstack([amplitude, frequency, phase, samples])
    controls
    return amplitude, frequency, phase, samples


@app.cell
def _(amplitude, frequency, np, phase, samples):
    x = np.linspace(0.0, 2.0 * np.pi, int(samples.value))
    signal = amplitude.value * np.sin(frequency.value * x + phase.value)
    return signal, x


@app.cell
def _(plt, signal, x):
    fig, ax = plt.subplots(figsize=(7, 3.8))
    ax.plot(x, signal, color="#1f77b4", linewidth=2, label="signal")
    ax.set_xlabel("x (rad)")
    ax.set_ylabel("amplitude")
    ax.set_title("Interactive sine wave")
    ax.grid(True, alpha=0.25)
    ax.legend(loc="upper right")
    fig
    return (fig,)


@app.cell
def _(mo, np, signal, x):
    summary = mo.md(
        f"""
        | Quantity | Value |
        | --- | --- |
        | Samples | {x.size} |
        | Peak | {np.max(signal):.3f} |
        | RMS | {np.sqrt(np.mean(signal**2)):.3f} |
        """
    )
    summary
    return (summary,)


if __name__ == "__main__":
    app.run()
