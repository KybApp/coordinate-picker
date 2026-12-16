"""Small helpers for writing code that works unchanged across
PyQt5/PyQt6 and QGIS 3.44/QGIS 4.x, where some enums moved from flat
class attributes into a nested scoped-enum class (e.g. Qt.LeftButton
vs Qt.MouseButton.LeftButton, or QgsVertexMarker.ICON_CROSS vs
QgsVertexMarker.IconType.ICON_CROSS).
"""


def resolve_enum(owner, scoped_name: str, member_name: str, fallback_owner=None):
    """Return owner.scoped_name.member_name if that scoped enum class
    exists, otherwise fall back to the flat member_name attribute on
    fallback_owner (or on owner itself if fallback_owner is not given).

    Works for both the "old" flat style (e.g. QgsSnappingConfig.AllLayers
    on QGIS < 3.26 / PyQt5) and the "new" scoped style (e.g.
    Qgis.SnappingMode.AllLayers on QGIS >= 3.26 / PyQt6), without needing
    to know in advance which one is in use.
    """
    scoped = getattr(owner, scoped_name, None)
    if scoped is not None:
        value = getattr(scoped, member_name, None)
        if value is not None:
            return value
    return getattr(fallback_owner if fallback_owner is not None else owner, member_name)
