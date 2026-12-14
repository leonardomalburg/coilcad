"""Live 3D viewer: a VTK window that follows a coil JSON file.

    python -m coilcad.viewer path/to/coil.json

The app writes the current design to that file; the viewer checks it
twice a second and rebuilds the solid when it changes, keeping the
camera unless the coil changed size a lot. Close the window to stop.
Runs as a separate process so the terminal app never waits on it.
"""

import json
import sys
from pathlib import Path

import vtk

from .cad import build
from .coil import Coil
from .inductance import estimate

POLL_MS = 500


class LiveViewer:
    def __init__(self, path: Path, snapshot: str | None = None):
        self.path = path
        self.snapshot = snapshot          # testing: write a PNG after every rebuild
        self.mtime = None
        self.size = None

        self.mapper = vtk.vtkPolyDataMapper()
        actor = vtk.vtkActor()
        actor.SetMapper(self.mapper)
        prop = actor.GetProperty()
        prop.SetColor(0.85, 0.55, 0.2)    # copper
        prop.SetSpecular(0.4)
        prop.SetSpecularPower(30)

        self.label = vtk.vtkTextActor()
        self.label.GetTextProperty().SetFontSize(16)
        self.label.GetTextProperty().SetColor(0.9, 0.9, 0.9)
        self.label.SetPosition(12, 12)

        self.ren = vtk.vtkRenderer()
        self.ren.AddActor(actor)
        self.ren.AddViewProp(self.label)
        self.ren.GradientBackgroundOn()
        self.ren.SetBackground(0.09, 0.09, 0.11)
        self.ren.SetBackground2(0.22, 0.24, 0.30)

        self.win = vtk.vtkRenderWindow()
        self.win.AddRenderer(self.ren)
        self.win.SetSize(900, 700)
        self.win.SetWindowName("coilcad 3D view (live)")

        self.iren = vtk.vtkRenderWindowInteractor()
        self.iren.SetRenderWindow(self.win)
        self.iren.SetInteractorStyle(vtk.vtkInteractorStyleTrackballCamera())

        axes = vtk.vtkAxesActor()
        self.marker = vtk.vtkOrientationMarkerWidget()
        self.marker.SetOrientationMarker(axes)
        self.marker.SetInteractor(self.iren)
        self.marker.SetViewport(0.85, 0.0, 1.0, 0.15)

    def reload(self, force=False) -> bool:
        try:
            mtime = self.path.stat().st_mtime
        except FileNotFoundError:
            return False
        if mtime == self.mtime and not force:
            return False
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            d.pop("derived", None)
            coil = Coil.from_dict(d)
            solid, _ = build(coil)
        except Exception as e:  # half-written file or invalid coil: try again next poll
            self.label.SetInput(f"waiting for a valid design ({e.__class__.__name__})")
            return False
        self.mtime = mtime
        self.mapper.SetInputData(solid.toVtkPolyData(tolerance=0.01, angularTolerance=0.2,
                                                     normals=True))
        ind = estimate(coil)
        self.label.SetInput(
            f"N = {coil.turns}   D = {coil.mean_dia:g} mm   d = {coil.wire_dia:g} mm   "
            f"p = {coil.pitch:g} mm   length = {coil.axial_extent:.2f} mm\n"
            f"L = {ind['L_uH']:.3f} uH (Wheeler)   {ind['L_ring_sum_uH']:.3f} uH (ring sum)")
        size = (coil.mean_dia, coil.axial_extent)
        if self.size is None or any(abs(a - b) / b > 0.15 for a, b in zip(size, self.size)):
            self._reset_camera()
        self.size = size
        self.ren.ResetCameraClippingRange()
        return True

    def _reset_camera(self):
        cam = self.ren.GetActiveCamera()
        cam.SetFocalPoint(0, 0, 0)
        cam.SetPosition(1.0, -2.2, 0.9)   # looking at the coil from the side, slightly above
        cam.SetViewUp(0, 0, 1)
        self.ren.ResetCamera()

    def _poll(self, *_):
        if self.reload():
            self.win.Render()
            self._snap()

    def _snap(self):
        if self.snapshot:
            w2i = vtk.vtkWindowToImageFilter()
            w2i.SetInput(self.win)
            w2i.Update()
            png = vtk.vtkPNGWriter()
            png.SetFileName(self.snapshot)
            png.SetInputConnection(w2i.GetOutputPort())
            png.Write()

    def run(self):
        self.reload(force=True)
        self.iren.Initialize()
        self.marker.EnabledOn()
        self.marker.InteractiveOff()
        self.win.Render()
        self._snap()
        self.iren.AddObserver("TimerEvent", self._poll)
        self.iren.CreateRepeatingTimer(POLL_MS)
        self.iren.Start()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print("usage: python -m coilcad.viewer coil.json [--snapshot out.png]")
        return 2
    snap = argv[argv.index("--snapshot") + 1] if "--snapshot" in argv else None
    LiveViewer(Path(argv[0]), snap).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
