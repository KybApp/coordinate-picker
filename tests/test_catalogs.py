import ast
import unittest
from configparser import ConfigParser
from pathlib import Path
from string import Formatter
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
LANGUAGES = "en ru de fr es it zh kk pt ja ko pl tr nl ro hu".split()


def placeholders(text):
    return sorted(
        field for _, field, _, _ in Formatter().parse(text) if field is not None
    )


class TestCatalogs(unittest.TestCase):
    def test_all_interface_strings_translated(self):
        sources = {
            "ID",
            "Easting (X)",
            "Northing (Y)",
            "Longitude (X)",
            "Latitude (Y)",
            "Latitude",
            "Longitude",
        }
        for filename in ("coordinate_picker.py", "dock_widget.py"):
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
                    self.assertEqual(
                        placeholders(source), placeholders(translation.text)
                    )
                    if "*.csv" in source:
                        self.assertIn("*.csv", translation.text)
                    if lang == "en":
                        self.assertEqual(source, translation.text)
                self.assertSetEqual(sources, seen)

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


if __name__ == "__main__":
    unittest.main()
