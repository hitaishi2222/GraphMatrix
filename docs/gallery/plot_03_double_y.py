"""Double-Y graph with left and right vertical axes.
=================================================

The ``double-y`` template places one series on the primary Y axis and another
on the secondary axis on the right. Each axis keeps its own label and scale.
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

project = Project("Double Y")
api = GraphMatrixAPI(project, CommandStack())
api.add_workbook("Detector")
api.add_worksheet("Detector", "Run1")

t = np.linspace(0.0, 60.0, 300)
voltage = 12.0 + 1.8 * np.sin(t / 5.0)
counts = 800.0 + 220.0 * np.cos(t / 7.0) + 35.0 * np.sin(t / 1.8)
api.add_column("Detector/Run1", "Time", "X", data=t.tolist(), units="s")
api.add_column("Detector/Run1", "Voltage", "Y", data=voltage.tolist(), units="V")
api.add_column("Detector/Run1", "Counts", "Y", data=counts.tolist(), units="counts")

api.create_graph(
    name="Voltage and counts",
    graph_type="double-y",
    source="Detector/Run1",
    x="Time",
    y="Voltage",
    style="line",
    replicate=False,
    title="Detector readout",
)
api.add_plot(
    "Voltage and counts",
    "Detector/Run1",
    "Time",
    "Counts",
    panel=1,
    y_axis="right",
    style="area",
)
api.set_property("Voltage and counts", "x_label", "time (s)")
api.set_property("Voltage and counts", "y_label", "voltage (V)", panel=1)
api.set_property("Voltage and counts", "y2_label", "counts", panel=1)

# %%
with tempfile.TemporaryDirectory() as tmp:
    png = Path(tmp) / "double_y.png"
    export_graph(
        project.graph("Voltage and counts"),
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
