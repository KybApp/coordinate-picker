import csv
import io
import sys
import tempfile
import unittest
from codecs import BOM_UTF8
from importlib import import_module
from pathlib import Path
from unittest.mock import patch

try:
    from qgis.core import (
        Qgis,
        QgsApplication,
        QgsCoordinateReferenceSystem,
        QgsPointXY,
        QgsProject,
        QgsRectangle,
        QgsVectorLayer,
    )
    from qgis.gui import QgsMapCanvas, QgsMapTool, QgsMessageBar
    from qgis.PyQt.QtCore import (
        QEvent,
        QLocale,
        QPoint,
        QSettings,
        Qt,
        QTimer,
        QT_VERSION_STR,
    )
    from qgis.PyQt.QtWidgets import QApplication, QFileDialog, QMainWindow, QMessageBox
except ModuleNotFoundError as exc:
    if exc.name != "qgis":
        raise
    raise unittest.SkipTest("Run with the Python launcher bundled with QGIS") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
factory = import_module(ROOT.name).classFactory
resolve_enum = import_module(f"{ROOT.name}.compat").resolve_enum
options_module = import_module(f"{ROOT.name}.coordinate_options")
dialog_module = import_module(f"{ROOT.name}.settings_dialog")
dock_module = import_module(f"{ROOT.name}.dock_widget")
plugin_module = import_module(f"{ROOT.name}.coordinate_picker")
localization = import_module(f"{ROOT.name}.localization")
WGS84 = "EPSG:4326"
WEB_MERCATOR = "EPSG:3857"


class TestIface:
    def __init__(self):
        self.window = QMainWindow()
        self.window.resize(1100, 700)
        self.canvas = QgsMapCanvas(self.window)
        self.canvas.setDestinationCrs(QgsCoordinateReferenceSystem(WGS84))
        self.canvas.setExtent(QgsRectangle(-10, -10, 10, 10))
        self.window.setCentralWidget(self.canvas)
        self.bar = QgsMessageBar(self.window)
        self.window.show()
        self.prior_tool = QgsMapTool(self.canvas)
        self.canvas.setMapTool(self.prior_tool)

    def mainWindow(self):
        return self.window

    def mapCanvas(self):
        return self.canvas

    def messageBar(self):
        return self.bar

    def addToolBar(self, name):
        self.toolbar = self.window.addToolBar(name)
        return self.toolbar

    def removeToolBarIcon(self, action):
        self.toolbar.removeAction(action)

    def addDockWidget(self, area, dock):
        self.window.addDockWidget(area, dock)

    def removeDockWidget(self, dock):
        self.window.removeDockWidget(dock)

    def addPluginToMenu(self, _menu, action):
        self.window.addAction(action)

    def removePluginMenu(self, _menu, action):
        self.window.removeAction(action)


class TestQgisRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QgsApplication([], False)
        cls.app.initQgis()
        print(f"QGIS {Qgis.QGIS_VERSION}; Qt {QT_VERSION_STR}", flush=True)

    def setUp(self):
        self.project = QgsProject.instance()
        self.project.clear()
        self.project.setCrs(QgsCoordinateReferenceSystem(WGS84))
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ini = str(Path(self.tmp.name) / "settings.ini")
        self.iface = TestIface()
        # QgisApp forwards project snapping settings to the main canvas.
        self.snapping_utils = self.iface.canvas.snappingUtils()
        self.project.snappingConfigChanged.connect(self.snapping_utils.setConfig)
        with (
            patch.object(dock_module, "QgsSettings", self.settings),
            patch.object(plugin_module, "qgis_locale", return_value="ru_RU"),
            patch.object(
                options_module,
                "_windows_separators",
                return_value={"sDecimal": ".", "sList": ";"},
            ),
        ):
            self.plugin = factory(self.iface)
            self.plugin.initGui()
        self.dock = self.plugin.dock_widget
        self.plugin.toggle_panel(True)
        self.app.processEvents()

    def tearDown(self):
        self.plugin.unload()
        self.project.snappingConfigChanged.disconnect(self.snapping_utils.setConfig)
        self.iface.window.close()
        self.app.processEvents()
        self.iface.canvas.setLayers([])
        self.project.clear()

    def settings(self):
        return QSettings(self.ini, resolve_enum(QSettings, "Format", "IniFormat"))

    def capture(self, x, y, *, snapped=False, button="LeftButton"):
        point = QgsPointXY(x, y)
        self.plugin.map_tool.canvasClicked.emit(
            point, snapped, resolve_enum(Qt, "MouseButton", button)
        )

    def headers(self):
        return [
            self.dock.table.horizontalHeaderItem(c).text()
            for c in range(self.dock.table.columnCount())
        ]

    def run_dialog(self, configure, accept):
        errors = []

        def close_dialog():
            dialog = QApplication.activeModalWidget()
            try:
                configure(dialog)
            except Exception as exc:
                errors.append(exc)
            finally:
                if accept and not errors:
                    dialog.accept()
                else:
                    dialog.reject()

        QTimer.singleShot(0, close_dialog)
        self.dock.btn_settings.click()
        if errors:
            raise errors[0]

    def test_pairs_settings_and_csv(self):
        self.assertEqual(self.dock.secondary_crs.authid(), WGS84)
        self.assertEqual(self.dock.secondary_options.precision, 6)
        self.assertEqual(self.dock.secondary_options.format, "decimal")
        self.assertFalse(self.dock.chk_second_pair.isChecked())
        self.assertFalse(self.dock.include_csv_crs)
        self.assertEqual(self.headers(), ["Номер", "Долгота", "Широта"])

        self.dock.btn_capture.click()
        self.capture(37.6173, 55.755826)
        self.capture(1, 1, button="RightButton")
        self.assertEqual(self.dock.table.rowCount(), 1)
        self.dock.table.item(0, 0).setText("A,1")
        self.dock.chk_second_pair.click()
        self.assertEqual(self.dock._table_row(0)[-2:], ["55.755826", "37.617300"])

        self.dock.crs_widget.setCrs(QgsCoordinateReferenceSystem(WEB_MERCATOR))
        self.assertEqual(
            self.headers(), ["Номер", "Восток", "Север", "Широта", "Долгота"]
        )
        self.assertGreater(
            float(self.dock._table_row(0)[1].replace(",", ".")), 4_000_000
        )
        self.assertEqual(self.plugin.map_tool._point_markers[0].label.text(), "A,1")
        checks = []

        def configure(dialog):
            self.assertEqual(dialog.primary.order_combo.itemText(0), "Восток / Север")
            self.assertEqual(dialog.primary.order_combo.itemText(1), "Север / Восток")
            dialog.primary.precision_spin.setValue(2)
            self.assertEqual(dialog.primary.example.text(), "456123.42 / 6178456.78")
            self.assertEqual(
                dialog.secondary.order_combo.itemText(0), "Долгота / Широта"
            )
            self.assertEqual(
                dialog.secondary.order_combo.itemText(1), "Широта / Долгота"
            )
            checks.append(
                (
                    dialog.primary.format_combo.isHidden(),
                    dialog.secondary.format_combo.isHidden(),
                )
            )
            dialog.primary.order_combo.setCurrentIndex(1)
            self.assertEqual(dialog.primary.example.text(), "6178456.78 / 456123.42")
            dialog.secondary.format_combo.setCurrentIndex(1)
            dialog.secondary.order_combo.setCurrentIndex(0)
            dialog.secondary.precision_spin.setValue(2)
            dialog.include_crs.setChecked(True)

        self.run_dialog(configure, False)
        self.assertFalse(self.dock.include_csv_crs)
        self.run_dialog(configure, True)
        self.assertEqual(checks, [(True, False), (True, False)])
        self.assertIn("EPSG:3857", self.dock.lbl_primary.text())
        self.assertIn("Градусы, минуты, секунды", self.dock.lbl_secondary.text())
        for summary in (self.dock.lbl_primary.text(), self.dock.lbl_secondary.text()):
            for axis in ("Восток", "Север", "Долгота", "Широта"):
                self.assertNotIn(axis, summary)
        self.assertEqual(
            self.headers(), ["Номер", "Север", "Восток", "Долгота", "Широта"]
        )
        self.assertEqual(self.dock._table_row(0)[-2:], ["37°37′02.28″", "55°45′20.97″"])
        for enabled, metadata, count in (
            (True, True, 2),
            (False, True, 1),
            (True, False, 0),
        ):
            self.dock.chk_second_pair.setChecked(enabled)
            self.dock.include_csv_crs = metadata
            stream = io.StringIO(newline="")
            self.dock._write_csv(stream)
            rows = list(csv.reader(io.StringIO(stream.getvalue()), delimiter=";"))
            self.assertEqual(rows[count], self.headers())
            self.assertEqual(rows[count + 1], self.dock._table_row(0))
            for i in range(count):
                self.assertTrue(
                    rows[i][0].startswith(f"Система координат {i + 1} - EPSG:")
                )

        path = Path(self.tmp.name) / "export.csv"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            self.dock.export_csv()
        self.assertTrue(path.read_bytes().startswith(BOM_UTF8))
        with path.open(encoding="utf-8-sig", newline="") as stream:
            self.assertEqual(next(csv.reader(stream, delimiter=";")), self.headers())

        self.dock._settings.sync()
        reopened = dock_module.CoordinatePickerDockWidget(
            self.iface, settings=self.settings()
        )
        self.assertEqual(reopened.current_crs().authid(), WEB_MERCATOR)
        self.assertEqual(reopened.primary_options.order, "yx")
        self.assertEqual(
            reopened.secondary_options, options_module.CoordinateOptions(2, "dms", "xy")
        )
        self.assertTrue(reopened.chk_second_pair.isChecked())
        self.assertTrue(reopened.include_csv_crs)
        self.assertEqual(reopened.table.rowCount(), 0)
        reopened.deleteLater()

    def test_primary_follows_project_until_explicit_selection(self):
        utm = QgsCoordinateReferenceSystem("EPSG:32637")
        mercator = QgsCoordinateReferenceSystem(WEB_MERCATOR)
        key = f"{dock_module.SETTINGS_KEY}/primaryCrs"
        self.assertEqual(self.dock.current_crs(), self.project.crs())
        self.project.setCrs(utm)
        self.assertEqual(self.dock.current_crs(), utm)
        self.assertIn(utm.authid(), self.dock.lbl_primary.text())
        self.assertFalse(self.settings().contains(key))
        self.dock.crs_widget.setCrs(mercator)
        self.project.setCrs(QgsCoordinateReferenceSystem(WGS84))
        self.assertEqual(self.dock.current_crs(), mercator)
        self.assertEqual(self.settings().value(key), WEB_MERCATOR)
        self.dock.btn_use_project_crs.click()
        self.assertEqual(self.dock.current_crs(), self.project.crs())
        self.assertFalse(self.settings().contains(key))
        self.project.setCrs(utm)
        self.assertEqual(self.dock.current_crs(), utm)

    def test_csv_unicode_round_trip_for_all_languages(self):
        crs = QgsCoordinateReferenceSystem("EPSG:32637")
        point = QgsPointXY(456123.42, 6178456.78)
        point_id = "Точка «Ә», 東京, 首尔, 서울, Łódź"
        for lang in sorted(localization.LANGUAGES):
            with self.subTest(language=lang):
                translate = localization.TranslationCatalog(lang).translate
                dock = dock_module.CoordinatePickerDockWidget(
                    self.iface,
                    translate=translate,
                    settings=self.settings(),
                )
                try:
                    dock.crs_widget.setCrs(crs)
                    dock.add_point_row(point, crs)
                    dock.table.item(0, 0).setText(point_id)
                    dock.include_csv_crs = True
                    path = Path(self.tmp.name) / f"coordinates-{lang}.csv"
                    with patch.object(
                        QFileDialog, "getSaveFileName", return_value=(str(path), "")
                    ):
                        dock.export_csv()
                    self.assertTrue(path.read_bytes().startswith(BOM_UTF8))
                    with path.open(encoding="utf-8-sig", newline="") as stream:
                        info, headers, row = list(
                            csv.reader(
                                stream, delimiter=dock.coordinate_locale.csv_delimiter
                            )
                        )
                    expected = translate("Coordinate system {number} - {crs}").format(
                        number=1, crs=options_module.crs_description(crs)
                    )
                    self.assertEqual(info, [expected])
                    self.assertEqual(
                        headers,
                        [translate(key) for key in ("ID", "Easting", "Northing")],
                    )
                    self.assertEqual(row[0], point_id)
                    self.assertEqual(row, dock._table_row(0))
                finally:
                    dock.deleteLater()

    def test_regional_decimal_and_list_separators(self):
        for decimal, delimiter in ((".", ";"), (",", ";"), (".", ",")):
            with (
                self.subTest(decimal=decimal, delimiter=delimiter),
                patch.object(
                    options_module,
                    "_windows_separators",
                    return_value={"sDecimal": decimal, "sList": delimiter},
                ),
            ):
                dock = dock_module.CoordinatePickerDockWidget(
                    self.iface, translate=self.dock._t, settings=self.settings()
                )
                try:
                    dock.add_point_row(QgsPointXY(2.25, 3.125), self.project.crs())
                    coordinates = [
                        "2.250".replace(".", decimal),
                        "3.125".replace(".", decimal),
                    ]
                    self.assertEqual(dock._table_row(0), ["1", *coordinates])
                    stream = io.StringIO(newline="")
                    dock._write_csv(stream)
                    self.assertEqual(
                        stream.getvalue().splitlines(),
                        [
                            delimiter.join(("Номер", "Долгота", "Широта")),
                            delimiter.join(("1", *coordinates)),
                        ],
                    )
                finally:
                    dock.deleteLater()

    def test_preview_markers_and_copy(self):
        self.assertTrue(self.dock.lbl_hover.isHidden())
        tool = self.plugin.map_tool
        self.dock.btn_capture.click()
        self.assertFalse(self.dock.lbl_hover.isHidden())
        hint = self.dock.lbl_hover.text()
        tool.mouseMoved.emit(QgsPointXY(2, 1), True)
        self.assertIn("Долгота: 2.000°", self.dock.lbl_hover.text())
        self.assertIn("с привязкой", self.dock.lbl_hover.text())
        tool.mouseMoved.emit(QgsPointXY(3, 1), False)
        self.assertNotIn("с привязкой", self.dock.lbl_hover.text())
        viewport = self.iface.canvas.viewport()
        QApplication.sendEvent(viewport, QEvent(resolve_enum(QEvent, "Type", "Leave")))
        self.assertEqual(self.dock.lbl_hover.text(), hint)
        self.capture(3, 1)
        self.capture(4, 2)
        self.dock.table.selectRow(1)
        self.dock.copy_selected_to_clipboard()
        self.assertEqual(
            QApplication.clipboard().text().splitlines()[1], "2\t4.000\t2.000"
        )
        self.dock.copy_all_to_clipboard()
        self.assertEqual(len(QApplication.clipboard().text().splitlines()), 3)
        self.dock.btn_capture.click()
        self.assertTrue(self.dock.lbl_hover.isHidden())
        self.assertIs(self.iface.canvas.mapTool(), self.iface.prior_tool)
        self.assertEqual(len(tool._point_markers), 2)
        self.iface.canvas.setDestinationCrs(QgsCoordinateReferenceSystem(WEB_MERCATOR))
        self.assertTrue(tool._point_markers[0].isVisible())
        self.dock.btn_capture.click()
        self.iface.canvas.setMapTool(self.iface.prior_tool)
        self.assertTrue(self.dock.lbl_hover.isHidden())
        yes = resolve_enum(QMessageBox, "StandardButton", "Yes")
        with patch.object(QMessageBox, "question", return_value=yes):
            self.dock.clear_table()
        self.assertFalse(tool._point_markers)
        self.assertEqual(self.dock.table.rowCount(), 0)

    def test_snapping_vertices_segments_and_restore(self):
        from qgis.core import QgsFeature, QgsGeometry, QgsSnappingConfig

        layer = QgsVectorLayer("LineString?crs=EPSG:4326", "line", "memory")
        feature = QgsFeature()
        feature.setGeometry(QgsGeometry.fromWkt("LINESTRING(-5 0, 5 0)"))
        layer.dataProvider().addFeatures([feature])
        layer.updateExtents()
        self.project.addMapLayer(layer)
        self.iface.canvas.setLayers([layer])
        self.iface.canvas.refresh()
        self.iface.canvas.waitWhileRendering()
        saved = QgsSnappingConfig(self.project.snappingConfig())
        self.dock.btn_capture.click()
        tool = self.plugin.map_tool
        for x, expected in ((-5, "hasVertex"), (0, "hasEdge")):
            pixel = self.iface.canvas.getCoordinateTransform().transform(x, 0)
            point, snapped, match = tool._snap(
                QPoint(round(pixel.x()), round(pixel.y()) + 2)
            )
            self.assertTrue(snapped)
            self.assertTrue(getattr(match, expected)())
            self.assertAlmostEqual(point.y(), 0)
        self.dock.chk_snapping.click()
        self.assertEqual(self.project.snappingConfig(), saved)
        self.assertFalse(tool._snap(QPoint(round(pixel.x()), round(pixel.y()) + 2))[1])
        self.dock.btn_capture.click()
        self.assertEqual(self.project.snappingConfig(), saved)

    def test_dms_carry_and_sign(self):
        options = options_module.CoordinateOptions(2, "dms")
        crs = QgsCoordinateReferenceSystem(WGS84)
        locale = QLocale("ru_RU")
        self.assertEqual(
            options.text(12 + 59 / 60 + 59.999 / 3600, crs, locale), "13°00′00,00″"
        )
        self.assertEqual(options.text(-0.5, crs, locale), "-0°30′00,00″")
