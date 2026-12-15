"""Error bars, a reference line, and a graph annotation.
=====================================================

This example uses the model-level commands for a reference line and annotation,
which are the same undoable commands the GUI uses.
"""

# %%
import tempfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.image as mpimg
import matplotlib.pyplot as plt
import numpy as np

from graphmatrix.core.commands import (
    AddAnnotationCommand,
    AddReferenceLineCommand,
    CommandStack,
)
from graphmatrix.core.io.export import export_graph
from graphmatrix.core.model import Annotation, Project, ReferenceLine
from graphmatrix.core.scripting.api import GraphMatrixAPI

project = Project("Error bars")
api = GraphMatrixAPI(project, CommandStack())
api.add_workbook("Calibration")
api.add_worksheet("Calibration", "Run1")

rng = np.random.default_rng(4)
x = np.linspace(0.0, 12.0, 24)
y = 2.4 * np.sin(x / 2.2) + 0.12 * x + rng.normal(0.0, 0.16, x.size)
yerr = 0.18 + 0.05 * np.abs(np.sin(x / 1.7))
api.add_column("Calibration/Run1", "X", "X", data=x.tolist(), units="s")
api.add_column("Calibration/Run1", "Signal", "Y", data=y.tolist())
api.add_column("Calibration/Run1", "Error", "YErr", data=yerr.tolist())

graph = api.create_graph(
    name="Calibration sweep",
    source="Calibration/Run1",
    x="X",
    y="Signal",
    style="errorbar",
    title="Calibration sweep",
)
graph.first_layer.plots[0].yerr = "Error"
api.commands.push(
    AddAnnotationCommand(
        graph,
        Annotation(text="mean baseline = 0", x=0.04, y=0.92, size=10.0),
    )
)
api.commands.push(
    AddReferenceLineCommand(
        graph.first_layer,
        ReferenceLine(orientation="h", position=0.0, label="baseline", width=1.2),
    )
)
api.set_property("Calibration sweep", "x_label", "time (s)")
api.set_property("Calibration sweep", "y_label", "signal (a.u.)")

# %%
with tempfile.TemporaryDirectory() as tmp:
    png = Path(tmp) / "error_bars.png"
    export_graph(
        project.graph("Calibration sweep"),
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
