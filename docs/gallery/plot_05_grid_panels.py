"""Grid layout: four panels with different plot styles.
====================================================

The ``grid`` template places panels in an R x C layout. Each panel has its own
plot style and axis labels while sharing the figure title and export settings.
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

project = Project("Grid panels")
api = GraphMatrixAPI(project, CommandStack())
api.add_workbook("Data")
api.add_worksheet("Data", "Run1")

x = np.linspace(0.0, 10.0, 120)
api.add_column("Data/Run1", "X", "X", data=x.tolist(), units="s")
api.add_column("Data/Run1", "Signal", "Y", data=(np.sin(x) * np.exp(-x / 12)).tolist())
api.add_column("Data/Run1", "Residual", "Y", data=(0.25 * np.cos(2.5 * x)).tolist())
api.add_column(
    "Data/Run1", "Counts", "Y", data=(8.0 + 5.0 * np.sin(x / 2.0) ** 2).tolist()
)
api.add_column("Data/Run1", "Trend", "Y", data=(0.4 + 0.08 * x).tolist())

api.create_graph(
    name="Four panels",
    graph_type="grid",
    rows=2,
    cols=2,
    source="Data/Run1",
    x="X",
    y="Signal",
    style="line",
    replicate=False,
    title="Four plotting styles",
)
api.add_plot(
    "Four panels",
    "Data/Run1",
    "X",
    "Residual",
    panel=2,
    style="scatter",
    legend="residual",
)
api.add_plot(
    "Four panels",
    "Data/Run1",
    "X",
    "Counts",
    panel=3,
    style="bar",
    legend="counts",
)
api.add_plot(
    "Four panels",
    "Data/Run1",
    "X",
    "Trend",
    panel=4,
    style="area",
    legend="trend",
)
for panel, xlabel, ylabel in (
    (1, "time (s)", "signal"),
    (2, "time (s)", "residual"),
    (3, "time (s)", "counts"),
    (4, "time (s)", "trend"),
):
    api.set_property("Four panels", "x_label", xlabel, panel=panel)
    api.set_property("Four panels", "y_label", ylabel, panel=panel)

# %%
with tempfile.TemporaryDirectory() as tmp:
    png = Path(tmp) / "grid_panels.png"
    export_graph(
        project.graph("Four panels"),
        project,
        png,
        width_mm=150.0,
        height_mm=130.0,
        dpi=160,
        theme="classic-light",
    )
    image = mpimg.imread(png)

fig, ax = plt.subplots(figsize=(7.5, 6.5))
ax.imshow(image)
ax.axis("off")
plt.show()
