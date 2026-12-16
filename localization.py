"""Load the plugin's Qt TS catalogs without compiled translations."""

from pathlib import Path

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QLocale, QXmlStreamReader

CATALOG_DIR = Path(__file__).resolve().parent / "i18n"
LANGUAGES = frozenset("en ru de fr es it zh kk pt ja ko pl tr nl ro hu".split())


def qgis_locale():
    settings = QgsSettings()
    if settings.value("locale/overrideFlag", False, type=bool):
        return settings.value("locale/userLocale", "", type=str)
    return QLocale.system().name()


class TranslationCatalog:
    def __init__(self, locale):
        language = (locale or "").replace("-", "_").split("_", 1)[0].lower()
        self._messages = {}
        if language == "en" or language not in LANGUAGES:
            return
        try:
            text = (CATALOG_DIR / f"coordinate_picker_{language}.ts").read_text(
                encoding="utf-8"
            )
        except (OSError, UnicodeError):
            return
        xml = QXmlStreamReader(text)
        while not xml.atEnd():
            xml.readNext()
            if xml.isDTD() and (
                xml.dtdPublicId() or xml.dtdSystemId() or xml.entityDeclarations()
            ):
                return
            if xml.isStartElement():
                break
        if xml.name() != "TS":
            return
        messages = {}
        while xml.readNextStartElement():
            if xml.name() == "context":
                messages.update(self._read_context(xml))
            else:
                xml.skipCurrentElement()
        while not xml.atEnd():
            xml.readNext()
        if not xml.hasError():
            self._messages = messages

    @staticmethod
    def _read_context(xml):
        name = ""
        messages = {}
        while xml.readNextStartElement():
            if xml.name() == "name":
                name = xml.readElementText()
            elif xml.name() == "message":
                source = translation = ""
                while xml.readNextStartElement():
                    if xml.name() == "source":
                        source = xml.readElementText()
                    elif (
                        xml.name() == "translation"
                        and not xml.attributes().hasAttribute("type")
                    ):
                        translation = xml.readElementText()
                    else:
                        xml.skipCurrentElement()
                if source and translation.strip():
                    messages[source] = translation
            else:
                xml.skipCurrentElement()
        return messages if name == "CoordinatePicker" else {}

    def translate(self, source):
        return self._messages.get(source, source)
