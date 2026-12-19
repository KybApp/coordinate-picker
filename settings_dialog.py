"""Dialog for configuring the two coordinate pairs and CSV output."""

from qgis.gui import QgsProjectionSelectionWidget
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QSpinBox,
    QVBoxLayout,
)

from .compat import resolve_enum
from .coordinate_options import CoordinateOptions, crs_description


class CoordinatePairEditor(QGroupBox):
    def __init__(self, title, crs, options, locale, *, editable_crs, translate):
        super().__init__(title)
        self._t = translate
        self._locale = locale
        self._crs = crs
        self.form = QFormLayout(self)
        self.crs_widget = None
        if editable_crs:
            self.crs_widget = QgsProjectionSelectionWidget()
            self.crs_widget.setCrs(crs)
            crs_field = self.crs_widget
        else:
            crs_field = QLabel(crs_description(crs))
            crs_field.setWordWrap(True)
        self.form.addRow(self._t("Coordinate system:"), crs_field)

        self.format_label = QLabel(self._t("Format:"))
        self.format_combo = QComboBox()
        self.format_combo.addItem(self._t("Decimal degrees"), "decimal")
        self.format_combo.addItem(self._t("Degrees, minutes, seconds"), "dms")
        self.format_combo.setCurrentIndex(self.format_combo.findData(options.format))
        self.form.addRow(self.format_label, self.format_combo)
        self.order_combo = QComboBox()
        self.form.addRow(self._t("Coordinate order:"), self.order_combo)
        self.precision_spin = QSpinBox()
        self.precision_spin.setRange(0, 12)
        self.precision_spin.setValue(options.precision)
        self.form.addRow(self._t("Decimal places:"), self.precision_spin)
        self.example = QLabel()
        self.example.setWordWrap(True)
        self.form.addRow(self._t("Example:"), self.example)

        self._update_crs(options.order)
        self.format_combo.currentIndexChanged.connect(self._update_example)
        self.order_combo.currentIndexChanged.connect(self._update_example)
        self.precision_spin.valueChanged.connect(self._update_example)
        if self.crs_widget is not None:
            self.crs_widget.crsChanged.connect(self._on_crs_changed)

    def _on_crs_changed(self, crs):
        self._crs = crs
        self._update_crs(self.order_combo.currentData())

    def _update_crs(self, order):
        show_format = self._crs.isGeographic()
        self.format_label.setVisible(show_format)
        self.format_combo.setVisible(show_format)
        self.order_combo.blockSignals(True)
        self.order_combo.clear()
        for key in ("xy", "yx"):
            axes = CoordinateOptions(0, order=key).axes(self._crs)
            self.order_combo.addItem(" / ".join(self._t(name) for _, name in axes), key)
        self.order_combo.setCurrentIndex(self.order_combo.findData(order))
        self.order_combo.blockSignals(False)
        self._update_example()

    def _update_example(self):
        options = self.options()
        sample = (
            (37.617356, 55.755826)
            if self._crs.isGeographic()
            else (456123.42, 6178456.78)
        )
        self.example.setText(
            " / ".join(
                options.text(sample[axis], self._crs, self._locale)
                for axis, _ in options.axes(self._crs)
            )
        )

    def crs(self):
        return self._crs

    def options(self):
        return CoordinateOptions(
            self.precision_spin.value(),
            self.format_combo.currentData(),
            self.order_combo.currentData(),
        )


class CoordinateSettingsDialog(QDialog):
    def __init__(self, dock):
        super().__init__(dock)
        self._t = dock._t
        self.setWindowTitle(self._t("Coordinate settings"))
        layout = QVBoxLayout(self)
        self.primary = CoordinatePairEditor(
            self._t("Primary coordinates"),
            dock.current_crs(),
            dock.primary_options,
            dock.coordinate_locale,
            editable_crs=False,
            translate=self._t,
        )
        self.secondary = CoordinatePairEditor(
            self._t("Second coordinate pair"),
            dock.secondary_crs,
            dock.secondary_options,
            dock.coordinate_locale,
            editable_crs=True,
            translate=self._t,
        )
        layout.addWidget(self.primary)
        layout.addWidget(self.secondary)
        self.include_crs = QCheckBox(
            self._t("Add coordinate system information to CSV")
        )
        self.include_crs.setChecked(dock.include_csv_crs)
        layout.addWidget(self.include_crs)

        buttons = QDialogButtonBox()
        cancel = resolve_enum(QDialogButtonBox, "StandardButton", "Cancel")
        buttons.addButton(cancel)
        buttons.rejected.connect(self.reject)
        accept_role = resolve_enum(QDialogButtonBox, "ButtonRole", "AcceptRole")
        apply_button = buttons.addButton(self._t("Apply"), accept_role)
        apply_button.setEnabled(self.secondary.crs().isValid())
        self.secondary.crs_widget.crsChanged.connect(
            lambda crs: apply_button.setEnabled(crs.isValid())
        )
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)
