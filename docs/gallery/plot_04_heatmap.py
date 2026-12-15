"""Heatmap from X, Y, and Z worksheet columns.
===========================================

A ``heatmap`` plot reads the Z column as the colour value. The exporter grids the
scattered XYZ samples and draws the colour bar and axis labels with the rest of
the figure.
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

project = Project("Heatmap")
api = GraphMatrixAPI(project, CommandStack())
api.add_workbook("Field")
api.add_worksheet("Field", "Grid")

x = np.linspace(-3.0, 3.0, 55)
y = np.linspace(-3.0, 3.0, 55)
xx, yy = np.meshgrid(x, y)
zz = (
    np.exp(-(xx**2 + yy**2) / 1.4)
    + 0.55 * np.exp(-((xx - 1.4) ** 2 + (yy + 1.0) ** 2) / 0.45)
    + 0.25 * np.exp(-((xx + 1.3) ** 2 + (yy - 1.2) ** 2) / 0.7)
)

api.add_column("Field/Grid", "X", "X", data=xx.ravel().tolist())
api.add_column("Field/Grid", "Y", "Y", data=yy.ravel().tolist())
api.add_column("Field/Grid", "Intensity", "Z", data=zz.ravel().tolist())

api.create_graph(
    name="Intensity map",
    source="Field/Grid",
    x="X",
    y="Y",
    style="heatmap",
    z="Intensity",
    cmap="viridis",
    title="Two-dimensional intensity",
)
api.set_property("Intensity map", "x_label", "x (mm)")
api.set_property("Intensity map", "y_label", "y (mm)")
api.set_property("Intensity map", "z_label", "intensity (a.u.)")

# %%
with tempfile.TemporaryDirectory() as tmp:
    png = Path(tmp) / "heatmap.png"
    export_graph(
        project.graph("Intensity map"),
        project,
        png,
        width_mm=130.0,
        height_mm=110.0,
        dpi=160,
        theme="classic-light",
    )
    image = mpimg.imread(png)

fig, ax = plt.subplots(figsize=(6.3, 5.2))
ax.imshow(image)
ax.axis("off")
plt.show()
