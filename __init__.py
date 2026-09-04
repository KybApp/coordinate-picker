# -*- coding: utf-8 -*-
"""
Coordinate Picker
==================
A QGIS plugin to click on the map canvas and capture point coordinates
in any coordinate reference system, formatted for easy copy/paste into
Excel (tab-separated X/Y columns).

Compatible with QGIS 3.44 LTR and QGIS 4.x (PyQt5 / PyQt6 safe imports
are handled throughout the plugin via qgis.PyQt).
"""


def classFactory(iface):
    """Load CoordinatePicker class from file CoordinatePicker.

    :param iface: A QGIS interface instance.
    :type iface: QgsInterface
    """
    from .coordinate_picker import CoordinatePickerPlugin
    return CoordinatePickerPlugin(iface)
