"""Main plugin class for Coordinate Picker."""

import os.path

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsPointXY,
    QgsProject,
)
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction

from .compat import resolve_enum
from .dock_widget import CoordinatePickerDockWidget
from .localization import TranslationCatalog, qgis_locale
from .map_tool import CoordinateCaptureTool


class CoordinatePickerPlugin:
    """QGIS Plugin Implementation."""

    def __init__(self, iface):
        self.iface = iface
        self.plugin_dir = os.path.dirname(__file__)
        self._t = TranslationCatalog(qgis_locale()).translate
        self.actions = []
        self.menu = "&" + self._t("Coordinate Picker")
        self.toolbar = self.iface.addToolBar(self._t("Coordinate Picker"))
        self.toolbar.setObjectName("CoordinatePickerToolbar")

        self.dock_widget = None
        self.map_tool = None
        self._previous_map_tool = None
        self._canvas = self.iface.mapCanvas()

    # --------------------------------------------------------------- setup
    def add_action(
        self,
        icon_path,
        text,
        callback,
        enabled_flag=True,
        add_to_menu=True,
        add_to_toolbar=True,
        status_tip=None,
        whats_this=None,
        parent=None,
        checkable=False,
    ):
        icon = QIcon(icon_path) if icon_path and os.path.exists(icon_path) else QIcon()
        action = QAction(icon, text, parent)
        action.triggered.connect(callback)
        action.setEnabled(enabled_flag)
        action.setCheckable(checkable)

        if status_tip is not None:
            action.setStatusTip(status_tip)
        if whats_this is not None:
            action.setWhatsThis(whats_this)
        if add_to_toolbar:
            self.toolbar.addAction(action)
        if add_to_menu:
            self.iface.addPluginToMenu(self.menu, action)

        self.actions.append(action)
        return action

    def initGui(self):
        icon_path = os.path.join(self.plugin_dir, "icons", "icon.png")
        self.toggle_action = self.add_action(
            icon_path,
            text=self._t("Coordinate Picker"),
            callback=self.toggle_panel,
            parent=self.iface.mainWindow(),
            status_tip=self._t("Show/hide the Coordinate Picker panel"),
            checkable=True,
        )

        # Build the dock widget up front (hidden) so the toolbar toggle
        # behaves predictably even before first use.
        self.dock_widget = CoordinatePickerDockWidget(
            self.iface, self.iface.mainWindow(), translate=self._t
        )
        dock_area = resolve_enum(Qt, "DockWidgetArea", "RightDockWidgetArea")
        self.iface.addDockWidget(dock_area, self.dock_widget)
        self.dock_widget.hide()
        self.dock_widget.visibilityChanged.connect(self._on_dock_visibility_changed)

        self.dock_widget.captureToggled.connect(self._on_capture_toggled)
        self.dock_widget.crsChanged.connect(self._on_crs_changed)

        self.map_tool = CoordinateCaptureTool(self._canvas)
        self.map_tool.canvasClicked.connect(self._on_canvas_clicked)
        self.map_tool.mouseMoved.connect(self._on_mouse_moved)
        self.map_tool.setAction(None)
        self.dock_widget.pointRenamed.connect(self.map_tool.rename_point_marker)
        self.dock_widget.pointsCleared.connect(self.map_tool.clear_point_markers)

        # Sync initial snapping settings and keep them in sync with the panel.
        self.map_tool.set_snapping_enabled(self.dock_widget.snapping_enabled())
        self.map_tool.set_snap_tolerance_px(self.dock_widget.snap_tolerance_px())
        self.dock_widget.snappingToggled.connect(self.map_tool.set_snapping_enabled)
        self.dock_widget.snapToleranceChanged.connect(
            self.map_tool.set_snap_tolerance_px
        )

    def unload(self):
        # Make sure our map tool isn't left active.
        if self._canvas.mapTool() == self.map_tool:
            self._deactivate_tool()
        if self.map_tool is not None:
            self.map_tool.dispose_markers()

        for action in self.actions:
            self.iface.removePluginMenu(self.menu, action)
            self.iface.removeToolBarIcon(action)
        del self.toolbar

        if self.dock_widget is not None:
            self.iface.removeDockWidget(self.dock_widget)
            self.dock_widget.deleteLater()
            self.dock_widget = None

        self.map_tool = None

    # -------------------------------------------------------------- panel
    def toggle_panel(self, checked):
        if self.dock_widget is None:
            return
        self.dock_widget.setVisible(checked)

    def _on_dock_visibility_changed(self, visible):
        self.toggle_action.blockSignals(True)
        self.toggle_action.setChecked(visible)
        self.toggle_action.blockSignals(False)
        if not visible:
            # Stop capturing when the panel is hidden.
            self.dock_widget.set_capturing(False)

    # ---------------------------------------------------------- map tool
    def _on_capture_toggled(self, enabled):
        if enabled:
            self._activate_tool()
        else:
            self._deactivate_tool()

    def _activate_tool(self):
        if self._canvas.mapTool() != self.map_tool:
            self._previous_map_tool = self._canvas.mapTool()
        self._canvas.setMapTool(self.map_tool)

    def _deactivate_tool(self):
        if self._canvas.mapTool() == self.map_tool:
            if self._previous_map_tool is not None:
                self._canvas.setMapTool(self._previous_map_tool)
            else:
                self._canvas.unsetMapTool(self.map_tool)

    def _on_crs_changed(self, crs):
        # Nothing extra needed right now; transforms are computed per-point,
        # using whatever CRS is selected at the moment of click/hover.
        pass

    # ------------------------------------------------------------ helpers
    def _transform_context(self):
        return QgsProject.instance().transformContext()

    def _transform_point(
        self, point: QgsPointXY, target_crs: QgsCoordinateReferenceSystem
    ):
        """Transform a point from the canvas CRS to target_crs."""
        canvas_crs = self._canvas.mapSettings().destinationCrs()
        if not target_crs.isValid() or canvas_crs == target_crs:
            return point
        transform = QgsCoordinateTransform(
            canvas_crs, target_crs, self._transform_context()
        )
        return transform.transform(point)

    def _to_latlon(self, point: QgsPointXY):
        """Transform a canvas-CRS point to WGS84 lat/lon. Returns (lat, lon)."""
        canvas_crs = self._canvas.mapSettings().destinationCrs()
        wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
        if canvas_crs == wgs84:
            transformed = point
        else:
            transform = QgsCoordinateTransform(
                canvas_crs, wgs84, self._transform_context()
            )
            transformed = transform.transform(point)
        # EPSG:4326 axis order in QGIS geometry API is (x=lon, y=lat).
        return transformed.y(), transformed.x()

    # -------------------------------------------------------------- events
    def _on_mouse_moved(self, point: QgsPointXY, snapped: bool):
        if self.dock_widget is None:
            return
        target_crs = self.dock_widget.current_crs()
        try:
            transformed = self._transform_point(point, target_crs)
            self.dock_widget.update_hover_label(
                transformed.x(), transformed.y(), snapped
            )
        except Exception:
            self.dock_widget.update_hover_error(
                self._t("Could not transform to the selected coordinate system.")
            )

    def _on_canvas_clicked(self, point: QgsPointXY, snapped: bool, button):
        left_button = resolve_enum(Qt, "MouseButton", "LeftButton")
        if button != left_button:
            return
        if self.dock_widget is None:
            return
        target_crs = self.dock_widget.current_crs()
        try:
            transformed = self._transform_point(point, target_crs)
        except Exception:
            self.iface.messageBar().pushWarning(
                self._t("Coordinate Picker"),
                self._t(
                    "Could not transform the clicked point to the selected "
                    "coordinate system. Point was not captured."
                ),
            )
            return

        lat = lon = None
        if self.dock_widget.capture_latlon():
            try:
                lat, lon = self._to_latlon(point)
            except Exception:
                lat = lon = None

        index, point_id = self.dock_widget.add_point_row(
            transformed.x(), transformed.y(), lat, lon, snapped
        )
        self.map_tool.add_point_marker(index, point_id, point)
