"""Coordinate display settings shared by the panel, dialog and export."""

from dataclasses import dataclass
from math import isfinite

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCsException,
)
from qgis.PyQt.QtCore import QLocale


@dataclass(frozen=True)
class CoordinateOptions:
    precision: int
    format: str = "decimal"
    order: str = "xy"

    @classmethod
    def load(cls, settings, key, default):
        try:
            precision = settings.value(f"{key}/precision", default.precision, type=int)
        except (TypeError, ValueError):
            precision = default.precision
        format_key = settings.value(f"{key}/format", default.format, type=str)
        order = settings.value(f"{key}/order", default.order, type=str)
        return cls(
            min(12, max(0, precision)),
            format_key if format_key in {"decimal", "dms"} else default.format,
            order if order in {"xy", "yx"} else default.order,
        )

    def save(self, settings, key):
        settings.setValue(f"{key}/precision", self.precision)
        settings.setValue(f"{key}/format", self.format)
        settings.setValue(f"{key}/order", self.order)

    def axes(self, crs):
        if crs.isGeographic():
            axes = ((0, "Longitude"), (1, "Latitude"))
        else:
            axes = ((0, "Easting"), (1, "Northing"))
        return axes[::-1] if self.order == "yx" else axes

    def text(self, value, crs, locale):
        if value is None or not isfinite(value):
            return ""
        if self.format != "dms" or not crs.isGeographic():
            return f"{value:.{self.precision}f}".replace(".", locale.decimalPoint())

        # Round total seconds before splitting, so neither minutes nor seconds reach 60.
        scale = 10**self.precision
        ticks = round(abs(value) * 3600 * scale)
        degrees, remainder = divmod(ticks, 3600 * scale)
        minutes, remainder = divmod(remainder, 60 * scale)
        seconds, fraction = divmod(remainder, scale)
        decimal = (
            f"{locale.decimalPoint()}{fraction:0{self.precision}d}"
            if self.precision
            else ""
        )
        sign = "-" if value < 0 and ticks else ""
        return f"{sign}{degrees}°{minutes:02d}′{seconds:02d}{decimal}″"


@dataclass(frozen=True)
class RegionalFormat:
    decimal: str
    csv_delimiter: str

    def decimalPoint(self):
        """Expose the decimal mark through the same API as QLocale."""
        return self.decimal

    @classmethod
    def system(cls):
        decimal = QLocale.system().decimalPoint() or "."
        values = _windows_separators()
        decimal = values.get("sDecimal") or decimal
        delimiter = values.get("sList", "")
        if len(delimiter) != 1 or delimiter in '\r\n\0"':
            delimiter = ";" if "," in decimal else ","
        return cls(decimal, delimiter)


def _windows_separators():
    """Read user overrides, which can differ from the locale defaults."""
    try:
        import winreg
    except ImportError:
        return {}

    values = {}
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, r"Control Panel\International"
        ) as key:
            for name in ("sDecimal", "sList"):
                try:
                    value, kind = winreg.QueryValueEx(key, name)
                    if kind == winreg.REG_SZ:
                        values[name] = value
                except OSError:
                    continue
    except OSError:
        return {}
    return values


def crs_description(crs):
    return " — ".join(part for part in (crs.authid(), crs.description()) if part)


def load_crs(settings, key, default):
    saved = settings.value(key, "", type=str)
    if saved:
        crs = QgsCoordinateReferenceSystem(saved)
        if crs.isValid():
            return crs
    return default


def save_crs(settings, key, crs):
    if crs.isValid():
        authid = crs.authid()
        if not authid or authid.startswith("USER:"):
            settings.setValue(key, "WKT:" + crs.toWkt())
        else:
            settings.setValue(key, authid)
    else:
        settings.remove(key)


def transform_coordinates(point, source, target, context):
    if not source.isValid() or not target.isValid():
        return None
    try:
        if source != target:
            point = QgsCoordinateTransform(source, target, context).transform(point)
    except QgsCsException:
        return None
    xy = point.x(), point.y()
    return xy if all(map(isfinite, xy)) else None
