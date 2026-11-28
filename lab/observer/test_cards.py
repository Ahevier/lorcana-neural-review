import json
from pathlib import Path
import tempfile
import unittest

from observer.cards import alias_index, card_catalog, resolve_card, safe_card_image_reference


HOST = "https://api.lorcana.ravensburger.com"


class CardCatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "data").mkdir()
        (self.root / "output/core").mkdir(parents=True)
        self.raw = {"cards": [
            {"id": 11, "fullName": "Example - Current", "fullIdentifier": "11/204 • EN • 4",
             "images": {"full": HOST + "/images/en/set4/11_abc.jpg"}},
            {"id": 1, "fullName": "Example - Earlier Printing", "images": {"full": HOST + "/images/en/set1/1_old.jpg"}},
        ]}
        self.compiled = {"definitions": {"card:11": {
            "label": "Example - Current", "cost": 3, "type": "Character", "colors": ["Ruby"],
            "inkable": True, "lore": 2, "strength": 3, "willpower": 4,
            "source_text": "Current corrected card text.", "base_name": "Example",
            "printed_name_aliases": ["Example - Alternate Capitalization"],
            "printing_aliases": [{"id": "card:1", "label": "Example - Earlier Printing", "printed_name": "Example"}],
        }}}
        self.write()

    def write(self):
        (self.root / "data/allCards.json").write_text(json.dumps(self.raw))
        (self.root / "output/core/executable.json").write_text(json.dumps(self.compiled))

    def test_current_canonical_metadata_and_official_art(self):
        catalog = card_catalog(self.root)
        card = catalog["card:11"]
        self.assertEqual(card["image_url"], HOST + "/images/en/set4/11_abc.jpg")
        self.assertEqual(card["image_printing_id"], "card:11")
        self.assertEqual(card["text"], "Current corrected card text.")
        self.assertEqual(card["inks"], ["Ruby"])
        self.assertEqual(card["image_alt"], "Example - Current")
        self.assertEqual(set(catalog), {"card:11"})

    def test_aliases_resolve_to_canonical_without_duplicate_cards(self):
        catalog = card_catalog(self.root)
        index = alias_index(catalog)
        for reference in ("card:11", 11, "11", "card:1", 1, "Example - Current",
                          "Example - Earlier Printing", "Example - Alternate Capitalization"):
            self.assertIs(resolve_card(catalog, reference, index), catalog["card:11"])
        self.assertIsNone(resolve_card(catalog, "Example", index))
        self.assertIsNone(resolve_card(catalog, "Unknown", index))

    def test_known_alternate_art_keeps_its_printing_identity(self):
        self.raw["cards"][0]["images"]["full"] = "https://evil.example/card.jpg"
        self.write()
        card = card_catalog(self.root)["card:11"]
        self.assertEqual(card["image_url"], HOST + "/images/en/set1/1_old.jpg")
        self.assertEqual(card["image_printing_id"], "card:1")
        self.assertEqual(card["text"], "Current corrected card text.")

    def test_missing_art_has_accessible_name_fallback(self):
        (self.root / "data/allCards.json").unlink()
        card = card_catalog(self.root)["card:11"]
        self.assertIsNone(card["image_url"])
        self.assertIn("Example - Current", card["fallback_label"])

    def test_cache_invalidates_when_source_changes(self):
        first = card_catalog(self.root)
        self.compiled["definitions"]["card:11"]["source_text"] = "A different current official text."
        self.write()
        second = card_catalog(self.root)
        self.assertNotEqual(first["card:11"]["text"], second["card:11"]["text"])
        self.assertIs(card_catalog(self.root), second)

    def test_ambiguous_name_is_omitted_but_canonical_ids_work(self):
        self.compiled["definitions"]["card:12"] = {"label": "Other Version", "printed_name_aliases": ["Example - Current"]}
        self.write()
        catalog = card_catalog(self.root)
        index = alias_index(catalog)
        self.assertNotIn("Example - Current", index)
        self.assertEqual(resolve_card(catalog, "card:11", index)["id"], "card:11")

    def test_outside_symlink_source_is_ignored(self):
        outside = self.root / "outside.json"
        outside.write_text(json.dumps(self.raw))
        # Use a separate sibling folder so the symlink leaves the configured root.
        nested = self.root / "nested"
        (nested / "data").mkdir(parents=True)
        (nested / "output/core").mkdir(parents=True)
        (nested / "data/allCards.json").symlink_to(outside)
        (nested / "output/core/executable.json").write_text(json.dumps(self.compiled))
        self.assertIsNone(card_catalog(nested)["card:11"]["image_url"])


class ImageReferenceTests(unittest.TestCase):
    def test_approved_https_image(self):
        value = HOST + "/images/en/set4/11_abcd1234.jpg"
        self.assertEqual(safe_card_image_reference(value), value)

    def test_malicious_or_unapproved_references(self):
        rejected = [None, 1, "", "javascript:alert(1)", "data:image/svg+xml,test",
            "http://api.lorcana.ravensburger.com/images/en/set1/1.jpg",
            "//api.lorcana.ravensburger.com/images/en/set1/1.jpg",
            "https://api.lorcana.ravensburger.com.evil.example/images/en/set1/1.jpg",
            "https://api.lorcana.ravensburger.com@evil.example/images/en/set1/1.jpg",
            "https://user:pass@api.lorcana.ravensburger.com/images/en/set1/1.jpg",
            "https://api.lorcana.ravensburger.com:443/images/en/set1/1.jpg",
            HOST + "/images/en/../secret.jpg", HOST + "/images/en/%2e%2e/secret.jpg",
            HOST + "/images//en/set1/1.jpg", HOST + "/images/en/set1/1.svg",
            HOST + "/images/en/set1/1.jpg?redirect=https://evil.example",
            HOST + "/images/en/set1/1.jpg#fragment", HOST + "/images/en/set1/1.jpg\n",
            "https://api.lorcana.ravensburger.com\\@evil.example/images/en/set1/1.jpg"]
        for value in rejected:
            with self.subTest(value=value):
                self.assertIsNone(safe_card_image_reference(value))


if __name__ == "__main__":
    unittest.main()
