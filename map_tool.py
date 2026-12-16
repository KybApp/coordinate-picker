"""Map tool used to capture point clicks on the canvas, with optional
snapping to vertices/segments of vector layers using QGIS's own
snapping engine (QgsSnappingUtils / QgsSnappingConfig / QgsPointLocator).
"""

from qgis.core import (
    Qgis,
    QgsPointLocator,
    QgsPointXY,
    QgsProject,
    QgsSnappingConfig,
    QgsTolerance,
)
from qgis.gui import QgsMapTool, QgsSnapIndicator, QgsVertexMarker
from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor, QCursor

from .compat import resolve_enum


class CoordinateCaptureTool(QgsMapTool):
    """A point-capture map tool with optional snapping.

    Emits:
        canvasClicked(QgsPointXY, bool, Qt.MouseButton) -- on left click:
            the captured point (snapped if snapping is enabled and a
            match was found), whether it was snapped, and the mouse
            button used.
        mouseMoved(QgsPointXY, bool) -- on every mouse move: the point
            under the cursor (snapped if applicable) and whether it was
            snapped. Used for the live "hover" readout.

    Snapping behaviour: while this tool is active and snapping is
    enabled, it temporarily applies its own snapping configuration
    (snap to vertices and segments of all visible vector layers, within
    an adjustable pixel tolerance) to the map canvas, and restores
    whatever configuration the project had before when the tool is
    deactivated or snapping is turned off. This means results are
    consistent regardless of whether the user has set up snapping in
    Project > Snapping Options.
    """

    canvasClicked = pyqtSignal(object, bool, object)
    mouseMoved = pyqtSignal(object, bool)

    def __init__(self, canvas):
        super().__init__(canvas)
        self.canvas = canvas
        self.setCursor(QCursor(resolve_enum(Qt, "CursorShape", "CrossCursor")))

        self.snapping_enabled = True
        self.snap_tolerance_px = 12

        # Marker shown at the last captured point (always drawn).
        self._marker = QgsVertexMarker(self.canvas)
        self._marker.setColor(QColor(220, 0, 0))
        self._marker.setIconSize(12)
        self._marker.setIconType(
            resolve_enum(QgsVertexMarker, "IconType", "ICON_CROSS")
        )
        self._marker.setPenWidth(2)
        self._marker.hide()

        # Standard QGIS snap indicator (the same magenta marker QGIS
        # itself shows while digitizing) - live while hovering.
        self._snap_indicator = QgsSnapIndicator(self.canvas)

        self._saved_snapping_config = None

    # ---------------------------------------------------------- settings
    def set_snapping_enabled(self, enabled: bool):
        self.snapping_enabled = enabled
        if self.isActive():
            self._apply_snapping_config()
        if not enabled:
            self._snap_indicator.setMatch(QgsPointLocator.Match())

    def set_snap_tolerance_px(self, px: int):
        self.snap_tolerance_px = max(1, int(px))
        if self.isActive() and self.snapping_enabled:
            self._apply_snapping_config()

    # ----------------------------------------------------- config swap
    def _apply_snapping_config(self):
        """Push a plugin-controlled snapping config (vertex+segment,
        all layers, N px tolerance) onto the project while this tool is
        active and snapping is enabled."""
        project = QgsProject.instance()
        config = QgsSnappingConfig(project.snappingConfig())
        config.setEnabled(True)

        all_layers = resolve_enum(Qgis, "SnappingMode", "AllLayers", QgsSnappingConfig)
        config.setMode(all_layers)

        # setTypeFlag() needs Qgis.SnappingTypes flags (Vertex | Segment),
        # not the legacy QgsSnappingConfig.SnappingType enum.
        applied = False
        try:
            snap_vertex = Qgis.SnappingType.Vertex
            snap_segment = Qgis.SnappingType.Segment
            flags = snap_vertex | snap_segment
            snapping_types = getattr(Qgis, "SnappingTypes", None)
            if snapping_types is not None:
                try:
                    flags = snapping_types(flags)
                except TypeError:
                    pass
            config.setTypeFlag(flags)
            applied = True
        except (AttributeError, TypeError):
            applied = False
        if not applied:
            vertex_and_segment = resolve_enum(
                Qgis, "SnappingType", "VertexAndSegment", QgsSnappingConfig
            )
            config.setType(vertex_and_segment)

        config.setTolerance(self.snap_tolerance_px)

        pixels = resolve_enum(Qgis, "UnitType", "Pixels", QgsTolerance)
        config.setUnits(pixels)

        project.setSnappingConfig(config)

    def _restore_snapping_config(self):
        if self._saved_snapping_config is not None:
            QgsProject.instance().setSnappingConfig(self._saved_snapping_config)
            self._saved_snapping_config = None

    # -------------------------------------------------------- lifecycle
    def activate(self):
        super().activate()
        self._saved_snapping_config = QgsSnappingConfig(
            QgsProject.instance().snappingConfig()
        )
        if self.snapping_enabled:
            self._apply_snapping_config()

    def deactivate(self):
        self._marker.hide()
        self._snap_indicator.setMatch(QgsPointLocator.Match())
        self._restore_snapping_config()
        super().deactivate()

    # ------------------------------------------------------------ snap
    def _snap(self, event_pos):
        """Try to snap the given QPoint (device/widget coords).

        Returns (QgsPointXY, was_snapped, match) where match is the raw
        QgsPointLocator.Match (invalid if not snapped / snapping off).
        """
        map_point = self.toMapCoordinates(event_pos)
        if not self.snapping_enabled:
            return map_point, False, QgsPointLocator.Match()

        try:
            match = self.canvas.snappingUtils().snapToMap(event_pos)
        except Exception:
            match = None

        if match is not None and match.isValid():
            return match.point(), True, match
        return map_point, False, QgsPointLocator.Match()

    # ---------------------------------------------------------- events
    def canvasMoveEvent(self, event):
        point, snapped, match = self._snap(event.pos())
        self._snap_indicator.setMatch(match)
        self.mouseMoved.emit(point, snapped)

    def canvasReleaseEvent(self, event):
        point, snapped, _match = self._snap(event.pos())
        self._show_marker(point)
        self.canvasClicked.emit(point, snapped, event.button())

    def _show_marker(self, point: QgsPointXY):
        self._marker.setCenter(point)
        self._marker.show()

    def clear_marker(self):
        self._marker.hide()
        self._snap_indicator.setMatch(QgsPointLocator.Match())
