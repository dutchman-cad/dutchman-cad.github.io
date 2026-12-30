import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import make_design_cards as cards
from check_page_cards import page_tags


class DesignPages(unittest.TestCase):
    def test_pages_match_the_gallery(self):
        for entry in json.loads((cards.DEMO / "gallery.json").read_text(encoding="utf-8")):
            with self.subTest(entry["id"]):
                written = (cards.DEMO / "d" / entry["id"] / "index.html").read_text(encoding="utf-8")
                self.assertEqual(written, cards.page(entry))

    def test_markup_in_a_title_survives_as_text(self):
        entry = {"id": "block", "title": "Block", "card": {"title": 'Block <"A" & B>', "line": "One block.", "credit": "By us (CC0)"}}
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "index.html"
            path.write_text(cards.page(entry), encoding="utf-8")
            self.assertEqual(page_tags(path)["og:title"], 'Block <"A" & B>')


class SitePages(unittest.TestCase):
    def test_title_comes_from_the_page(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "contribute").mkdir()
            page = root / "contribute/index.html"
            page.write_text('<meta property="og:title" content="Help &amp; fix">', encoding="utf-8")
            with mock.patch.object(cards, "ROOT", root):
                drawn = cards.page_artwork("contribute")
                self.assertIn("<h1>Help &amp; fix</h1>", drawn)
                self.assertEqual(drawn.count("<li>"), 4)
                page.write_text("<title>Help</title>", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "no og:title"):
                    cards.page_artwork("contribute")

    def test_donate_shows_the_ship(self):
        self.assertIn("data:image/svg+xml;base64,", cards.page_artwork("donate"))


if __name__ == "__main__":
    unittest.main()
