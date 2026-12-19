"""Dock widget: CRS selector, live readout, results table, and actions."""

import csv

from qgis.core import QgsCoordinateReferenceSystem, QgsPointXY, QgsProject, QgsSettings
from qgis.gui import QgsProjectionSelectionWidget
from qgis.PyQt.QtCore import QSignalBlocker, Qt, pyqtSignal
from qgis.PyQt.QtGui import QKeySequence
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QDialog,
    QDockWidget,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

try:
    from qgis.PyQt.QtGui import QShortcut
except ImportError:
    from qgis.PyQt.QtWidgets import QShortcut

from .compat import resolve_enum
from .coordinate_options import (
    CoordinateOptions,
    RegionalFormat,
    crs_description,
    load_crs,
    save_crs,
    transform_coordinates,
)
from .settings_dialog import CoordinateSettingsDialog

SETTINGS_KEY = "CoordinatePicker"


class CoordinatePickerDockWidget(QDockWidget):
    """The panel the user interacts with."""

    # Emitted when the user toggles the "capture" button on/off.
    captureToggled = pyqtSignal(bool)
    # Emitted when snapping is turned on/off.
    snappingToggled = pyqtSignal(bool)
    # Emitted when the snap tolerance (in pixels) changes.
    snapToleranceChanged = pyqtSignal(int)
    pointRenamed = pyqtSignal(int, str)
    pointsCleared = pyqtSignal()

    def __init__(self, iface, parent=None, *, translate=str, settings=None):
        super().__init__(parent)
        self._t = translate
        self.setWindowTitle(self._t("Coordinate Picker"))
        self.setObjectName("CoordinatePickerDockWidget")
        self.iface = iface

        # Keep original coordinates and CRS so changing either output CRS
        # never relabels old values or transforms already rounded numbers.
        self._points = []
        self._next_auto_id = 1
        self._settings = QgsSettings() if settings is None else settings
        self.coordinate_locale = RegionalFormat.system()
        self.primary_options = CoordinateOptions.load(
            self._settings, f"{SETTINGS_KEY}/primary", CoordinateOptions(3)
        )
        self.secondary_options = CoordinateOptions.load(
            self._settings,
            f"{SETTINGS_KEY}/secondary",
            CoordinateOptions(6, order="yx"),
        )
        self.secondary_crs = load_crs(
            self._settings,
            f"{SETTINGS_KEY}/secondaryCrs",
            QgsCoordinateReferenceSystem("EPSG:4326"),
        )
        self.include_csv_crs = self._settings.value(
            f"{SETTINGS_KEY}/includeCsvCrs", False, type=bool
        )
        self._last_hover = None

        self._build_ui()
        project = QgsProject.instance()
        saved_crs = load_crs(
            self._settings, f"{SETTINGS_KEY}/primaryCrs", QgsCoordinateReferenceSystem()
        )
        self._follow_project_crs = not saved_crs.isValid()
        self.crs_widget.setCrs(project.crs() if self._follow_project_crs else saved_crs)
        self._refresh_coordinate_display()
        self._connect_signals()
        project.crsChanged.connect(self._on_project_crs_changed)

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        root = QWidget()
        layout = QVBoxLayout()
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        # --- CRS row -----------------------------------------------------
        crs_row = QHBoxLayout()
        crs_label = QLabel(self._t("Coordinate system:"))
        crs_row.addWidget(crs_label)
        layout.addLayout(crs_row)

        self.crs_widget = QgsProjectionSelectionWidget()
        # CrsOption is exposed both as a scoped enum (QGIS 4 / newer SIP)
        # and as flat class attributes (QGIS 3.x); support both safely.
        current_crs_option = getattr(
            getattr(
                QgsProjectionSelectionWidget, "CrsOption", QgsProjectionSelectionWidget
            ),
            "CurrentCrs",
            None,
        )
        if current_crs_option is not None:
            self.crs_widget.setOptionVisible(current_crs_option, False)
        layout.addWidget(self.crs_widget)

        crs_buttons = QHBoxLayout()
        self.btn_use_project_crs = QPushButton(self._t("Use project CRS"))
        self.btn_use_project_crs.setToolTip(
            self._t("Set the coordinate system back to the current QGIS project CRS.")
        )
        crs_buttons.addWidget(self.btn_use_project_crs)
        crs_buttons.addStretch()
        layout.addLayout(crs_buttons)

        # --- Snapping ----------------------------------------------------
        snap_row = QHBoxLayout()
        self.chk_snapping = QCheckBox(self._t("Snap to vertices/segments"))
        self.chk_snapping.setChecked(
            self._settings.value(f"{SETTINGS_KEY}/snapping", True, type=bool)
        )
        self.chk_snapping.setToolTip(
            self._t(
                "When enabled, clicking near a vertex or line/polygon edge of\n"
                "any visible vector layer snaps the captured point to it."
            )
        )
        snap_row.addWidget(self.chk_snapping)
        snap_row.addWidget(QLabel(self._t("Tolerance:")))
        self.spin_snap_tolerance = QSpinBox()
        self.spin_snap_tolerance.setRange(1, 100)
        self.spin_snap_tolerance.setValue(
            self._settings.value(f"{SETTINGS_KEY}/snapTolerance", 12, type=int)
        )
        self.spin_snap_tolerance.setSuffix(self._t(" px"))
        self.spin_snap_tolerance.setToolTip(
            self._t("Snapping search radius, in screen pixels.")
        )
        snap_row.addWidget(self.spin_snap_tolerance)
        snap_row.addStretch()
        layout.addLayout(snap_row)

        # --- Capture toggle + live readout --------------------------------
        capture_row = QHBoxLayout()
        self.btn_capture = QPushButton(self._t("Start picking points"))
        self.btn_capture.setCheckable(True)
        self.btn_capture.setToolTip(
            self._t("Enable, then click anywhere on the map canvas to capture a point.")
        )
        capture_row.addWidget(self.btn_capture)
        layout.addLayout(capture_row)

        self.lbl_hover = QLabel(self._t("Hover the map to preview coordinates here."))
        self.lbl_hover.setWordWrap(True)
        self.lbl_hover.setStyleSheet("color: #555555;")
        layout.addWidget(self.lbl_hover)
        self.lbl_hover.hide()

        # --- Options ---------------------------------------------------
        opts_row = QHBoxLayout()
        self.lbl_primary = QLabel()
        self.lbl_primary.setWordWrap(True)
        self.btn_settings = QPushButton(self._t("Configure…"))
        opts_row.addWidget(self.lbl_primary, 1)
        opts_row.addWidget(self.btn_settings)
        layout.addLayout(opts_row)
        self.chk_second_pair = QCheckBox(self._t("Add a second coordinate pair"))
        self.chk_second_pair.setChecked(
            self._settings.value(f"{SETTINGS_KEY}/secondPair", False, type=bool)
        )
        layout.addWidget(self.chk_second_pair)
        self.lbl_secondary = QLabel()
        self.lbl_secondary.setWordWrap(True)
        layout.addWidget(self.lbl_secondary)

        # --- Table -------------------------------------------------------
        self.table = QTableWidget()
        self.table.setSelectionBehavior(
            resolve_enum(QAbstractItemView, "SelectionBehavior", "SelectRows")
        )
        self.table.setSelectionMode(
            resolve_enum(QAbstractItemView, "SelectionMode", "ExtendedSelection")
        )
        # Only the ID column is user-editable (double-click or F2); all
        # coordinate/snapped cells stay read-only.
        self.table.setEditTriggers(
            resolve_enum(QAbstractItemView, "EditTrigger", "DoubleClicked")
            | resolve_enum(QAbstractItemView, "EditTrigger", "EditKeyPressed")
        )
        self.table.horizontalHeader().setSectionResizeMode(
            resolve_enum(QHeaderView, "ResizeMode", "Stretch")
        )
        self.table.verticalHeader().setVisible(True)
        layout.addWidget(self.table, stretch=1)

        # --- Action buttons ------------------------------------------------
        action_row = QHBoxLayout()
        self.btn_copy_selected = QPushButton(self._t("Copy selected"))
        self.btn_copy_all = QPushButton(self._t("Copy all"))
        self.btn_export_csv = QPushButton(self._t("Export CSV\u2026"))
        self.btn_clear = QPushButton(self._t("Clear"))
        action_row.addWidget(self.btn_copy_selected)
        action_row.addWidget(self.btn_copy_all)
        action_row.addWidget(self.btn_export_csv)
        action_row.addWidget(self.btn_clear)
        layout.addLayout(action_row)

        hint = QLabel(
            self._t(
                "Tip: double-click a point's ID to rename it. Select rows (or "
                "use \u201cCopy all\u201d), then paste directly into Excel \u2014 "
                "each column lands in its own cell."
            )
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #777777; font-style: italic;")
        layout.addWidget(hint)

        root.setLayout(layout)
        self.setWidget(root)

        # Keyboard shortcut for copy while table has focus.
        copy_seq = resolve_enum(QKeySequence, "StandardKey", "Copy")
        self._copy_shortcut = QShortcut(QKeySequence(copy_seq), self.table)
        self._copy_shortcut.activated.connect(self.copy_selected_to_clipboard)

    def _pairs(self):
        pairs = [(self.current_crs(), self.primary_options)]
        if self.chk_second_pair.isChecked():
            pairs.append((self.secondary_crs, self.secondary_options))
        return pairs

    def _pair_summary(self, crs, options):
        parts = [crs_description(crs)]
        if crs.isGeographic():
            parts.append(
                self._t("Degrees, minutes, seconds")
                if options.format == "dms"
                else self._t("Decimal degrees")
            )
        parts.append(f"{self._t('Decimal places:')} {options.precision}")
        return " · ".join(filter(None, parts))

    def _refresh_coordinate_display(self):
        self.lbl_primary.setText(
            self._pair_summary(self.current_crs(), self.primary_options)
        )
        self.lbl_secondary.setText(
            self._pair_summary(self.secondary_crs, self.secondary_options)
        )
        self.lbl_secondary.setVisible(self.chk_second_pair.isChecked())
        self._rebuild_table()
        self._refresh_hover()

    def _open_coordinate_settings(self):
        dialog = CoordinateSettingsDialog(self)
        try:
            if dialog.exec() != resolve_enum(QDialog, "DialogCode", "Accepted"):
                return
            self.primary_options = dialog.primary.options()
            self.secondary_options = dialog.secondary.options()
            self.secondary_crs = dialog.secondary.crs()
            self.include_csv_crs = dialog.include_crs.isChecked()
            self.primary_options.save(self._settings, f"{SETTINGS_KEY}/primary")
            self.secondary_options.save(self._settings, f"{SETTINGS_KEY}/secondary")
            save_crs(self._settings, f"{SETTINGS_KEY}/secondaryCrs", self.secondary_crs)
            self._settings.setValue(
                f"{SETTINGS_KEY}/includeCsvCrs", self.include_csv_crs
            )
            self._refresh_coordinate_display()
        finally:
            dialog.deleteLater()

    # --------------------------------------------------------------- wiring
    def _connect_signals(self):
        self.btn_use_project_crs.clicked.connect(self._sync_crs_to_project)
        self.crs_widget.crsChanged.connect(self._on_crs_changed)
        self.btn_capture.toggled.connect(self._on_capture_toggled)
        self.btn_settings.clicked.connect(self._open_coordinate_settings)
        self.chk_second_pair.toggled.connect(self._on_second_pair_toggled)
        self.btn_copy_selected.clicked.connect(self.copy_selected_to_clipboard)
        self.btn_copy_all.clicked.connect(self.copy_all_to_clipboard)
        self.btn_export_csv.clicked.connect(self.export_csv)
        self.btn_clear.clicked.connect(self.clear_table)
        self.chk_snapping.toggled.connect(self.snappingToggled)
        self.spin_snap_tolerance.valueChanged.connect(self.snapToleranceChanged)
        self.chk_snapping.toggled.connect(
            lambda enabled: self._settings.setValue(f"{SETTINGS_KEY}/snapping", enabled)
        )
        self.spin_snap_tolerance.valueChanged.connect(
            lambda value: self._settings.setValue(
                f"{SETTINGS_KEY}/snapTolerance", value
            )
        )
        self.table.itemChanged.connect(self._on_table_item_changed)

    def _sync_crs_to_project(self):
        self._follow_project_crs = True
        self._settings.remove(f"{SETTINGS_KEY}/primaryCrs")
        self._on_project_crs_changed()

    def _on_project_crs_changed(self):
        if self._follow_project_crs:
            with QSignalBlocker(self.crs_widget):
                self.crs_widget.setCrs(QgsProject.instance().crs())
            self._refresh_coordinate_display()

    def _on_crs_changed(self, crs):
        self._follow_project_crs = not crs.isValid()
        save_crs(self._settings, f"{SETTINGS_KEY}/primaryCrs", crs)
        self._refresh_coordinate_display()

    def _on_second_pair_toggled(self, enabled):
        self._settings.setValue(f"{SETTINGS_KEY}/secondPair", enabled)
        self._refresh_coordinate_display()

    def _on_capture_toggled(self, checked):
        self._set_capture_display(checked)
        self.captureToggled.emit(checked)

    def _set_capture_display(self, checked):
        if checked:
            self.btn_capture.setText(
                self._t("Stop picking points (click map to capture)")
            )
        else:
            self.btn_capture.setText(self._t("Start picking points"))
        self.reset_hover()
        self.lbl_hover.setVisible(checked)

    # ------------------------------------------------------------- helpers
    def current_crs(self) -> QgsCoordinateReferenceSystem:
        crs = self.crs_widget.crs()
        if not crs.isValid():
            crs = QgsProject.instance().crs()
        return crs

    def set_capturing(self, enabled: bool, *, notify=True):
        """Programmatically set the capture toggle state (blocks signal loop)."""
        if self.btn_capture.isChecked() != enabled:
            self.btn_capture.blockSignals(True)
            self.btn_capture.setChecked(enabled)
            self.btn_capture.blockSignals(False)
        if notify:
            self._on_capture_toggled(enabled)
        else:
            self._set_capture_display(enabled)

    def snapping_enabled(self) -> bool:
        return self.chk_snapping.isChecked()

    def snap_tolerance_px(self) -> int:
        return self.spin_snap_tolerance.value()

    def reset_hover(self):
        self._last_hover = None
        self.lbl_hover.setText(self._t("Hover the map to preview coordinates here."))

    def update_hover(self, point, source_crs, snapped):
        if not self.btn_capture.isChecked():
            return
        self._last_hover = (QgsPointXY(point), source_crs, snapped)
        self._refresh_hover()

    def _refresh_hover(self):
        if self._last_hover is None:
            return
        point, source_crs, snapped = self._last_hover
        crs = self.current_crs()
        xy = transform_coordinates(
            point, source_crs, crs, QgsProject.instance().transformContext()
        )
        if xy is None:
            message = self._t("Could not transform to the selected coordinate system.")
            self.lbl_hover.setText(f"\u26a0 {message}")
            return
        options = self.primary_options
        suffix = "°" if crs.isGeographic() and options.format == "decimal" else ""
        snap_note = "  \u2728 " + self._t("snapped") if snapped else ""
        self.lbl_hover.setText(
            "   |   ".join(
                f"{self._t(label)}: {options.text(xy[axis], crs, self.coordinate_locale)}{suffix}"
                for axis, label in options.axes(crs)
            )
            + snap_note
        )

    # --------------------------------------------------------------- table
    def add_point_row(self, point, source_crs, snapped=False):
        """Store a newly captured point and append it to the table."""
        point_id = str(self._next_auto_id)
        self._next_auto_id += 1
        self._points.append(
            {
                "id": point_id,
                "point": QgsPointXY(point),
                "crs": source_crs,
                "snapped": snapped,
            }
        )
        self._append_table_row(len(self._points) - 1)
        self.table.scrollToBottom()
        return len(self._points) - 1, point_id

    def _append_table_row(self, point_index, pairs=None, context=None):
        entry = self._points[point_index]
        if pairs is None:
            pairs = self._pairs()
            context = QgsProject.instance().transformContext()
        values = [entry["id"]]
        for crs, options in pairs:
            xy = transform_coordinates(entry["point"], entry["crs"], crs, context)
            values.extend(
                options.text(
                    xy[axis] if xy is not None else None, crs, self.coordinate_locale
                )
                for axis, _ in options.axes(crs)
            )
        row = self.table.rowCount()
        self.table.blockSignals(True)
        try:
            self.table.insertRow(row)
            for col, text in enumerate(values):
                item = QTableWidgetItem(text)
                if col:
                    flags = item.flags()
                    not_editable = resolve_enum(Qt, "ItemFlag", "ItemIsEditable")
                    item.setFlags(flags & ~not_editable)
                # Remember which stored point this cell belongs to, so an
                # ID edit can be written back even after re-sorting/rebuild.
                item.setData(resolve_enum(Qt, "ItemDataRole", "UserRole"), point_index)
                self.table.setItem(row, col, item)
        finally:
            self.table.blockSignals(False)

    def _rebuild_table(self):
        """Rebuild the entire table from self._points using the current
        column layout. This is the single place columns are added or
        removed, so existing row data is never left in the wrong column
        (e.g. after toggling Lat/Lon capture on/off)."""
        pairs = self._pairs()
        headers = [self._t("ID")]
        tooltips = [""]
        for crs, options in pairs:
            for _, label in options.axes(crs):
                headers.append(self._t(label))
                tooltips.append(self._pair_summary(crs, options))
        selected_rows = {idx.row() for idx in self.table.selectedIndexes()}
        self.table.blockSignals(True)
        try:
            self.table.setRowCount(0)
            self.table.setColumnCount(len(headers))
            self.table.setHorizontalHeaderLabels(headers)
            for col, tooltip in enumerate(tooltips):
                self.table.horizontalHeaderItem(col).setToolTip(tooltip)
        finally:
            self.table.blockSignals(False)
        context = QgsProject.instance().transformContext()
        for i in range(len(self._points)):
            self._append_table_row(i, pairs, context)
            if i in selected_rows:
                for col in range(self.table.columnCount()):
                    self.table.item(i, col).setSelected(True)

    def _on_table_item_changed(self, item):
        if item.column() != 0:
            return
        point_index = item.data(resolve_enum(Qt, "ItemDataRole", "UserRole"))
        if point_index is None or point_index >= len(self._points):
            return
        new_id = item.text().strip()
        if not new_id:
            # Don't allow a blank ID; restore the previous value.
            self.table.blockSignals(True)
            item.setText(self._points[point_index]["id"])
            self.table.blockSignals(False)
            return
        self._points[point_index]["id"] = new_id
        self.pointRenamed.emit(point_index, new_id)

    def clear_table(self):
        if self.table.rowCount() == 0:
            return
        std_yes = resolve_enum(QMessageBox, "StandardButton", "Yes")
        std_no = resolve_enum(QMessageBox, "StandardButton", "No")
        reply = QMessageBox.question(
            self,
            self._t("Clear results"),
            self._t("Remove all {count} captured point(s)?").format(
                count=self.table.rowCount()
            ),
            std_yes | std_no,
            std_no,
        )
        if reply == std_yes:
            self._points = []
            self._next_auto_id = 1
            self.table.setRowCount(0)
            self.pointsCleared.emit()

    def _table_to_tsv(self, rows_indices):
        headers = ["ID"]
        for crs, options in self._pairs():
            headers.extend(label for _, label in options.axes(crs))
        lines = ["\t".join(headers)]
        for r in rows_indices:
            lines.append("\t".join(self._table_row(r)))
        return "\n".join(lines)

    def _table_row(self, row):
        return [
            self.table.item(row, col).text() for col in range(self.table.columnCount())
        ]

    def _write_csv(self, stream):
        writer = csv.writer(stream, delimiter=self.coordinate_locale.csv_delimiter)
        if self.include_csv_crs:
            for index, (crs, _) in enumerate(self._pairs(), 1):
                label = self._t("Coordinate system {number} - {crs}").format(
                    number=index, crs=crs_description(crs)
                )
                writer.writerow([label])
        writer.writerow(
            [
                self.table.horizontalHeaderItem(col).text()
                for col in range(self.table.columnCount())
            ]
        )
        for row in range(self.table.rowCount()):
            writer.writerow(self._table_row(row))

    def copy_selected_to_clipboard(self):
        selected_rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
        if not selected_rows:
            self.copy_all_to_clipboard()
            return
        text = self._table_to_tsv(selected_rows)
        QApplication.clipboard().setText(text)
        self.iface.messageBar().pushSuccess(
            self._t("Coordinate Picker"),
            self._t(
                "Copied {count} row(s) to clipboard \u2014 paste into Excel."
            ).format(count=len(selected_rows)),
        )

    def copy_all_to_clipboard(self):
        if self.table.rowCount() == 0:
            self.iface.messageBar().pushWarning(
                self._t("Coordinate Picker"), self._t("No captured points to copy yet.")
            )
            return
        text = self._table_to_tsv(range(self.table.rowCount()))
        QApplication.clipboard().setText(text)
        self.iface.messageBar().pushSuccess(
            self._t("Coordinate Picker"),
            self._t(
                "Copied all {count} row(s) to clipboard \u2014 paste into Excel."
            ).format(count=self.table.rowCount()),
        )

    def export_csv(self):
        if self.table.rowCount() == 0:
            self.iface.messageBar().pushWarning(
                self._t("Coordinate Picker"),
                self._t("No captured points to export yet."),
            )
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            self._t("Export captured points"),
            "coordinates.csv",
            self._t("CSV files (*.csv)"),
        )
        if not path:
            return
        try:
            # The BOM distinguishes UTF-8 from legacy Windows encodings on import.
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                self._write_csv(f)
            self.iface.messageBar().pushSuccess(
                self._t("Coordinate Picker"),
                self._t("Exported to {path}").format(path=path),
            )
        except OSError as exc:
            QMessageBox.critical(
                self,
                self._t("Export failed"),
                self._t("Could not write file:\n{error}").format(error=exc),
            )
