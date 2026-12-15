"""Quick start: a two-series line graph.
=====================================

This example builds a small project with typed columns, adds a graph, adds a
second series, labels the axes, and exports the graph to PNG with GraphMatrix's
publication exporter.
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

project = Project("Quick start")
api = GraphMatrixAPI(project, CommandStack())
api.add_workbook("Measurements")
api.add_worksheet("Measurements", "Run1")

x = np.linspace(0.0, 2.0 * np.pi, 300)
api.add_column("Measurements/Run1", "X", "X", data=x.tolist(), units="rad")
api.add_column("Measurements/Run1", "Sin", "Y", data=np.sin(x).tolist())
api.add_column("Measurements/Run1", "Cos", "Y", data=np.cos(x).tolist())

api.add_graph(
    "Trigonometric functions",
    source="Measurements/Run1",
    x="X",
    y="Sin",
    style="line+symbol",
    legend="sin(x)",
    title="Sine and cosine",
)
api.add_plot(
    "Trigonometric functions",
    "Measurements/Run1",
    "X",
    "Cos",
    style="line",
    legend="cos(x)",
)
api.set_property("Trigonometric functions", "x_label", "x (rad)")
api.set_property("Trigonometric functions", "y_label", "amplitude")

# %%
with tempfile.TemporaryDirectory() as tmp:
    png = Path(tmp) / "quick_start.png"
    export_graph(
        project.graph("Trigonometric functions"),
        project,
        png,
        width_mm=150.0,
        height_mm=90.0,
        dpi=160,
        theme="classic-light",
    )
    image = mpimg.imread(png)

fig, ax = plt.subplots(figsize=(7.5, 4.5))
ax.imshow(image)
ax.axis("off")
plt.show()
