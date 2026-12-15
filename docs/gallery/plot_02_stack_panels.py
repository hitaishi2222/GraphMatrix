"""Stacked panels shared across one X axis.
========================================

The ``stack`` template arranges panels vertically. All panels share X, each
panel has its own Y label, and every series is drawn with the same exporter used
by the GUI.
"""

# %%
import tempfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.image as mpimg
import matplotlib.pyplot as plt
import numpy as np

from graphmatrix.core.commands import CommandStack
from graphmatrix.core.io.export import export_graph
from graphmatrix.core.model import Project
from graphmatrix.core.scripting.api import GraphMatrixAPI

project = Project("Stacked panels")
api = GraphMatrixAPI(project, CommandStack())
api.add_workbook("Signals")
api.add_worksheet("Signals", "Run1")

t = np.linspace(0.0, 12.0, 500)
api.add_column("Signals/Run1", "Time", "X", data=t.tolist(), units="s")
api.add_column(
    "Signals/Run1", "Signal", "Y", data=(np.sin(t) + 0.3 * np.sin(3 * t)).tolist()
)
api.add_column("Signals/Run1", "Cosine", "Y", data=np.cos(t).tolist())
api.add_column(
    "Signals/Run1",
    "Decay",
    "Y",
    data=(np.exp(-t / 4.0) * np.cos(2.0 * t)).tolist(),
)

api.create_graph(
    name="Stacked signals",
    graph_type="stack",
    panels=3,
    source="Signals/Run1",
    x="Time",
    y="Signal",
    style="line",
    replicate=False,
    title="Shared-time panels",
)
api.add_plot(
    "Stacked signals",
    "Signals/Run1",
    "Time",
    "Cosine",
    panel=2,
    style="line",
)
api.add_plot(
    "Stacked signals",
    "Signals/Run1",
    "Time",
    "Decay",
    panel=3,
    style="area",
)
for panel, label in ((1, "signal"), (2, "cosine"), (3, "decay")):
    api.set_property("Stacked signals", "y_label", label, panel=panel)
    api.set_property("Stacked signals", "x_label", "time (s)", panel=panel)

# %%
with tempfile.TemporaryDirectory() as tmp:
    png = Path(tmp) / "stacked_panels.png"
    export_graph(
        project.graph("Stacked signals"),
        project,
        png,
        width_mm=140.0,
        height_mm=160.0,
        dpi=160,
        theme="classic-light",
    )
    image = mpimg.imread(png)

fig, ax = plt.subplots(figsize=(6.3, 7.2))
ax.imshow(image)
ax.axis("off")
plt.show()
