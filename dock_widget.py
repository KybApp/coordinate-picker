"""Dock widget: CRS selector, live readout, results table, and actions."""

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsMessageLog,
    QgsProject,
)
from qgis.gui import QgsProjectionSelectionWidget
from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtGui import QKeySequence
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QDockWidget,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QShortcut,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .compat import resolve_enum


class CoordinatePickerDockWidget(QDockWidget):
    """The panel the user interacts with."""

    # Emitted when the user toggles the "capture" button on/off.
    captureToggled = pyqtSignal(bool)
    # Emitted when the target CRS changes.
    crsChanged = pyqtSignal(object)  # QgsCoordinateReferenceSystem
    # Emitted when snapping is turned on/off.
    snappingToggled = pyqtSignal(bool)
    # Emitted when the snap tolerance (in pixels) changes.
    snapToleranceChanged = pyqtSignal(int)
    pointRenamed = pyqtSignal(int, str)
    pointsCleared = pyqtSignal()

    def __init__(self, iface, parent=None, *, translate=str):
        super().__init__(parent)
        self._t = translate
        self.setWindowTitle(self._t("Coordinate Picker"))
        self.setObjectName("CoordinatePickerDockWidget")
        self.iface = iface

        # Internal source of truth for captured points. Each entry is a
        # dict: {id, x, y, lat, lon, snapped}. The table widget is always
        # rebuilt from this list, so toggling columns on/off (e.g.
        # Lat/Lon) never misaligns already-captured rows.
        self._points = []
        self._next_auto_id = 1

        self._build_ui()
        self._connect_signals()
        self._sync_crs_to_project()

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
        self.chk_snapping.setChecked(True)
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
        self.spin_snap_tolerance.setValue(12)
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

        # --- Options ---------------------------------------------------
        opts_row = QHBoxLayout()
        self.chk_latlon = QCheckBox(self._t("Also capture Lat/Lon (EPSG:4326)"))
        self.chk_latlon.setToolTip(
            self._t(
                "Adds two extra columns with the geographic latitude/longitude,\n"
                "regardless of which coordinate system X/Y are shown in."
            )
        )
        opts_row.addWidget(self.chk_latlon)
        layout.addLayout(opts_row)

        prec_row = QHBoxLayout()
        prec_row.addWidget(QLabel(self._t("Decimal places:")))
        self.spin_precision = QSpinBox()
        self.spin_precision.setRange(0, 12)
        self.spin_precision.setValue(3)
        prec_row.addWidget(self.spin_precision)
        prec_row.addStretch()
        layout.addLayout(prec_row)

        # --- Table -------------------------------------------------------
        self.table = QTableWidget(0, 4)
        self._rebuild_table()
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

    def _column_layout(self):
        """Return the ordered list of (key, header_label) for the current
        options, e.g. with/without Lat/Lon columns."""
        crs = self.current_crs()
        x_label, y_label = self._axis_labels(crs)
        columns = [("id", "ID"), ("x", x_label), ("y", y_label)]
        if self.chk_latlon.isChecked() if hasattr(self, "chk_latlon") else False:
            columns += [("lat", "Latitude"), ("lon", "Longitude")]
        return columns

    def _axis_labels(self, crs: QgsCoordinateReferenceSystem):
        """Return sensible (X, Y) column labels for the given CRS."""
        try:
            is_geographic = crs.isGeographic()
        except Exception:
            QgsMessageLog.logMessage(
                self._t(
                    "Could not determine if CRS is geographic; "
                    "defaulting to projected axis labels."
                ),
                self._t("Coordinate Picker"),
                resolve_enum(Qgis, "MessageLevel", "Warning"),
            )
            is_geographic = False
        if is_geographic:
            return ("Longitude (X)", "Latitude (Y)")
        return ("Easting (X)", "Northing (Y)")

    # --------------------------------------------------------------- wiring
    def _connect_signals(self):
        self.btn_use_project_crs.clicked.connect(self._sync_crs_to_project)
        self.crs_widget.crsChanged.connect(self._on_crs_changed)
        self.btn_capture.toggled.connect(self._on_capture_toggled)
        self.chk_latlon.toggled.connect(lambda _: self._rebuild_table())
        self.btn_copy_selected.clicked.connect(self.copy_selected_to_clipboard)
        self.btn_copy_all.clicked.connect(self.copy_all_to_clipboard)
        self.btn_export_csv.clicked.connect(self.export_csv)
        self.btn_clear.clicked.connect(self.clear_table)
        self.chk_snapping.toggled.connect(self.snappingToggled)
        self.spin_snap_tolerance.valueChanged.connect(self.snapToleranceChanged)
        self.table.itemChanged.connect(self._on_table_item_changed)

    def _sync_crs_to_project(self):
        project_crs = QgsProject.instance().crs()
        self.crs_widget.setCrs(project_crs)

    def _on_crs_changed(self, crs):
        self._rebuild_table()
        self.crsChanged.emit(self.current_crs())

    def _on_capture_toggled(self, checked):
        if checked:
            self.btn_capture.setText(
                self._t("Stop picking points (click map to capture)")
            )
        else:
            self.btn_capture.setText(self._t("Start picking points"))
            self.lbl_hover.setText(
                self._t("Hover the map to preview coordinates here.")
            )
        self.captureToggled.emit(checked)

    # ------------------------------------------------------------- helpers
    def current_crs(self) -> QgsCoordinateReferenceSystem:
        crs = self.crs_widget.crs()
        if not crs.isValid():
            crs = QgsProject.instance().crs()
        return crs

    def set_capturing(self, enabled: bool):
        """Programmatically set the capture toggle state (blocks signal loop)."""
        if self.btn_capture.isChecked() != enabled:
            self.btn_capture.blockSignals(True)
            self.btn_capture.setChecked(enabled)
            self.btn_capture.blockSignals(False)
        self._on_capture_toggled(enabled)

    def precision(self) -> int:
        return self.spin_precision.value()

    def capture_latlon(self) -> bool:
        return self.chk_latlon.isChecked()

    def snapping_enabled(self) -> bool:
        return self.chk_snapping.isChecked()

    def snap_tolerance_px(self) -> int:
        return self.spin_snap_tolerance.value()

    def update_hover_label(self, x, y, snapped=False, unit_suffix=""):
        p = self.precision()
        snap_note = "  \u2728 " + self._t("snapped") if snapped else ""
        self.lbl_hover.setText(
            f"X: {x:.{p}f}{unit_suffix}   |   Y: {y:.{p}f}{unit_suffix}{snap_note}"
        )

    def update_hover_error(self, message: str):
        self.lbl_hover.setText(f"\u26a0 {message}")

    # --------------------------------------------------------------- table
    def add_point_row(self, x, y, lat=None, lon=None, snapped=False):
        """Store a newly captured point and append it to the table."""
        point_id = str(self._next_auto_id)
        self._next_auto_id += 1
        self._points.append(
            {
                "id": point_id,
                "x": x,
                "y": y,
                "lat": lat,
                "lon": lon,
                "snapped": snapped,
            }
        )
        self._append_table_row(len(self._points) - 1)
        self.table.scrollToBottom()
        return len(self._points) - 1, point_id

    def _format_value(self, key, entry):
        p = self.precision()
        if key == "id":
            return entry["id"]
        if key == "snapped":
            return "Yes" if entry["snapped"] else "No"
        value = entry.get(key)
        if value is None:
            return ""
        return f"{value:.{p}f}"

    def _append_table_row(self, point_index):
        entry = self._points[point_index]
        columns = self._column_layout()
        row = self.table.rowCount()
        self.table.blockSignals(True)
        try:
            self.table.insertRow(row)
            for col, (key, _label) in enumerate(columns):
                item = QTableWidgetItem(self._format_value(key, entry))
                if key != "id":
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
        columns = self._column_layout()
        self.table.blockSignals(True)
        try:
            self.table.setRowCount(0)
            self.table.setColumnCount(len(columns))
            self.table.setHorizontalHeaderLabels(
                [self._t(label) for _key, label in columns]
            )
        finally:
            self.table.blockSignals(False)
        for i in range(len(self._points)):
            self._append_table_row(i)

    def _on_table_item_changed(self, item):
        columns = self._column_layout()
        col = item.column()
        if col < 0 or col >= len(columns):
            return
        key, _label = columns[col]
        if key != "id":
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
        headers = [label for _key, label in self._column_layout()]
        lines = ["\t".join(headers)]
        for r in rows_indices:
            cells = []
            for c in range(self.table.columnCount()):
                item = self.table.item(r, c)
                cells.append(item.text() if item else "")
            lines.append("\t".join(cells))
        return "\n".join(lines)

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
            import csv

            with open(path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                headers = [label for _key, label in self._column_layout()]
                writer.writerow(headers)
                for r in range(self.table.rowCount()):
                    writer.writerow(
                        [
                            self.table.item(r, c).text()
                            if self.table.item(r, c)
                            else ""
                            for c in range(self.table.columnCount())
                        ]
                    )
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
