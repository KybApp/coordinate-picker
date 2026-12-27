import ast
import unittest
from configparser import ConfigParser
from pathlib import Path
from string import Formatter
from unicodedata import category

from defusedxml import ElementTree

ROOT = Path(__file__).resolve().parents[1]
LANGUAGES = "en ru de fr es it zh kk pt ja ko pl tr nl ro hu".split()


def placeholders(text):
    return sorted(
        field for _, field, _, _ in Formatter().parse(text) if field is not None
    )


class TestCatalogs(unittest.TestCase):
    def test_all_interface_strings_translated(self):
        sources = {
            "Easting",
            "Northing",
            "Latitude",
            "Longitude",
        }
        for filename in (
            "coordinate_picker.py",
            "dock_widget.py",
            "settings_dialog.py",
        ):
            tree = ast.parse((ROOT / filename).read_text(encoding="utf-8"))
            sources.update(
                node.args[0].value
                for node in ast.walk(tree)
                if isinstance(node, ast.Call)
                and getattr(node.func, "attr", None) == "_t"
                and isinstance(node.args[0], ast.Constant)
            )
        for lang in LANGUAGES:
            with self.subTest(lang=lang):
                root = ElementTree.parse(ROOT / "i18n" / f"coordinate_picker_{lang}.ts")
                self.assertEqual(root.getroot().get("language"), lang)
                seen = set()
                for message in root.findall(
                    "./context[name='CoordinatePicker']/message"
                ):
                    source = message.findtext("source")
                    translation = message.find("translation")
                    self.assertNotIn(source, seen)
                    seen.add(source)
                    self.assertIsNotNone(translation)
                    self.assertIsNone(translation.get("type"))
                    self.assertTrue(translation.text.strip())
                    self.assertNotIn("\ufffd", translation.text)
                    self.assertFalse(
                        any(
                            category(char) == "Cc" and char not in "\n\t"
                            for char in translation.text
                        ),
                        source,
                    )
                    self.assertEqual(
                        placeholders(source), placeholders(translation.text)
                    )
                    if "*.csv" in source:
                        self.assertIn("*.csv", translation.text)
                    if lang == "en":
                        self.assertEqual(source, translation.text)
                self.assertSetEqual(sources, seen)

    def test_russian_and_kazakh_coordinate_settings_terms(self):
        expected = {
            "Configure…": ("Настроить…", "Баптау…"),
            "Add a second coordinate pair": (
                "Добавить вторую пару координат",
                "Екінші координаттар жұбын қосу",
            ),
            "Degrees, minutes, seconds": (
                "Градусы, минуты, секунды",
                "Градус, минут, секунд",
            ),
            "Decimal degrees": ("Десятичные градусы", "Ондық градус"),
            "Coordinate system {number} - {crs}": (
                "Система координат {number} - {crs}",
                "Координаттар жүйесі {number} - {crs}",
            ),
            "Format:": ("Формат:", "Пішім:"),
            "Coordinate order:": ("Порядок координат:", "Координаттар реті:"),
            "Example:": ("Пример:", "Мысал:"),
            "Coordinate settings": ("Настройка координат", "Координаттарды баптау"),
            "Primary coordinates": ("Основные координаты", "Негізгі координаттар"),
            "Second coordinate pair": (
                "Вторая пара координат",
                "Екінші координаттар жұбы",
            ),
            "Add coordinate system information to CSV": (
                "Добавить информацию о системе координат в CSV",
                "CSV файлына координаттар жүйесі туралы ақпаратты қосу",
            ),
            "Apply": ("Применить", "Қолдану"),
        }
        for index, lang in enumerate(("ru", "kk")):
            root = ElementTree.parse(ROOT / "i18n" / f"coordinate_picker_{lang}.ts")
            messages = {
                message.findtext("source"): message.findtext("translation")
                for message in root.findall(
                    "./context[name='CoordinatePicker']/message"
                )
            }
            for source, translations in expected.items():
                with self.subTest(lang=lang, source=source):
                    self.assertEqual(messages[source], translations[index])

    def test_localized_plugin_metadata(self):
        config = ConfigParser()
        config.read(ROOT / "metadata.txt", encoding="utf-8")
        metadata = config["general"]
        self.assertEqual(metadata["name"], "Coordinate Picker")
        self.assertEqual(metadata["qgisMinimumVersion"], "3.28")
        self.assertEqual(metadata["qgisMaximumVersion"], "4.99")
        for field in ("name", "description", "about", "tags"):
            self.assertEqual(metadata[field], metadata[f"{field}[en]"])
            for lang in LANGUAGES:
                with self.subTest(field=field, lang=lang):
                    self.assertTrue(metadata[f"{field}[{lang}]"].strip())

    def test_metadata_changelog_starts_with_current_release(self):
        config = ConfigParser()
        config.read(ROOT / "metadata.txt", encoding="utf-8")
        metadata = config["general"]
        changelog = metadata["changelog"].splitlines()
        self.assertGreaterEqual(len(changelog), 2)
        self.assertEqual(changelog[0], metadata["version"])
        self.assertTrue(changelog[1].startswith("- "))
        self.assertTrue(changelog[1][2:].strip())


if __name__ == "__main__":
    unittest.main()
