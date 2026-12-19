"""Map tool used to capture point clicks on the canvas, with optional
snapping to vertices/segments of vector layers using QGIS's own
snapping engine (QgsSnappingUtils / QgsSnappingConfig / QgsPointLocator).
"""

from qgis.core import (
    Qgis,
    QgsCoordinateTransform,
    QgsCsException,
    QgsPointLocator,
    QgsPointXY,
    QgsProject,
    QgsSnappingConfig,
    QgsTolerance,
)
from qgis.gui import QgsMapTool, QgsSnapIndicator, QgsVertexMarker
from qgis.PyQt.QtCore import QEvent, Qt, pyqtSignal
from qgis.PyQt.QtGui import QBrush, QColor, QCursor, QPen
from qgis.PyQt.QtWidgets import QGraphicsSimpleTextItem

from .compat import resolve_enum


class CapturedPointMarker(QgsVertexMarker):
    """Draw a captured point and its table ID on the map canvas."""

    def __init__(self, canvas, point, crs, point_id):
        super().__init__(canvas)
        self.source_point = QgsPointXY(point)
        self.source_crs = crs
        self.setColor(QColor(220, 0, 0))
        self.setIconSize(12)
        self.setIconType(resolve_enum(QgsVertexMarker, "IconType", "ICON_CROSS"))
        self.setPenWidth(2)
        self.label = QGraphicsSimpleTextItem(self)
        font = self.label.font()
        font.setBold(True)
        self.label.setFont(font)
        self.label.setBrush(QBrush(QColor(25, 25, 25)))
        self.label.setPen(QPen(QColor(255, 255, 255), 1))
        self.set_point_id(point_id)

    def set_point_id(self, point_id):
        self.label.setText(point_id)
        self.label.setPos(9, -self.label.boundingRect().height() / 2)

    def place(self, destination_crs, transform_context):
        point = self.source_point
        if (
            self.source_crs.isValid()
            and destination_crs.isValid()
            and self.source_crs != destination_crs
        ):
            try:
                point = QgsCoordinateTransform(
                    self.source_crs, destination_crs, transform_context
                ).transform(point)
            except QgsCsException:
                self.hide()
                return
        self.setCenter(point)
        self.show()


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
    pointerLeft = pyqtSignal()

    def __init__(self, canvas):
        super().__init__(canvas)
        self.canvas = canvas
        self._viewport = canvas.viewport()
        self._viewport.installEventFilter(self)
        self.setCursor(QCursor(resolve_enum(Qt, "CursorShape", "CrossCursor")))

        self.snapping_enabled = True
        self.snap_tolerance_px = 12

        self._point_markers = {}
        self.canvas.destinationCrsChanged.connect(self._reposition_markers)

        # Standard QGIS snap indicator (the same magenta marker QGIS
        # itself shows while digitizing) - live while hovering.
        self._snap_indicator = QgsSnapIndicator(self.canvas)

        self._saved_snapping_config = None

    # ---------------------------------------------------------- settings
    def set_snapping_enabled(self, enabled: bool):
        self.snapping_enabled = enabled
        if self.isActive():
            if enabled:
                self._apply_snapping_config()
            elif self._saved_snapping_config is not None:
                QgsProject.instance().setSnappingConfig(self._saved_snapping_config)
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
    def eventFilter(self, watched, event):
        if watched is self._viewport and self.isActive():
            if event.type() == resolve_enum(QEvent, "Type", "Leave"):
                self._snap_indicator.setMatch(QgsPointLocator.Match())
                self.pointerLeft.emit()
            elif event.type() == resolve_enum(QEvent, "Type", "Enter"):
                self._preview_at(self._viewport.mapFromGlobal(QCursor.pos()))
        return super().eventFilter(watched, event)

    def canvasMoveEvent(self, event):
        self._preview_at(event.pos())

    def _preview_at(self, position):
        if not self._viewport.rect().contains(position):
            return
        point, snapped, match = self._snap(position)
        self._snap_indicator.setMatch(match)
        self.mouseMoved.emit(point, snapped)

    def canvasReleaseEvent(self, event):
        point, snapped, _match = self._snap(event.pos())
        self.canvasClicked.emit(point, snapped, event.button())

    def add_point_marker(self, index, point_id, point):
        settings = self.canvas.mapSettings()
        crs = settings.destinationCrs()
        marker = CapturedPointMarker(self.canvas, point, crs, point_id)
        self._point_markers[index] = marker
        marker.place(crs, settings.transformContext())

    def rename_point_marker(self, index, point_id):
        marker = self._point_markers.get(index)
        if marker is not None:
            marker.set_point_id(point_id)

    def _reposition_markers(self):
        settings = self.canvas.mapSettings()
        for marker in self._point_markers.values():
            marker.place(settings.destinationCrs(), settings.transformContext())

    def clear_point_markers(self):
        for marker in self._point_markers.values():
            self.canvas.scene().removeItem(marker)
        self._point_markers.clear()

    def dispose_markers(self):
        self._viewport.removeEventFilter(self)
        self.canvas.destinationCrsChanged.disconnect(self._reposition_markers)
        self.clear_point_markers()
        self._snap_indicator.setMatch(QgsPointLocator.Match())
