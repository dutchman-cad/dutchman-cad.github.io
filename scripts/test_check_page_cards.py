import json
import struct
import tempfile
import unittest
from pathlib import Path

from check_page_cards import SITE, design_card_problems, page_card_problems

ROOT = Path(__file__).resolve().parent.parent


def markup(image, url=SITE + "help/"):
    return f'''<!doctype html><html><head>
<meta property="og:title" content="A page"><meta property="og:description" content="About one thing.">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{image}"><meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630"><meta property="og:image:alt" content="A picture">
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:image" content="{image}">
</head></html>'''


def png(width, height):
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", width, height)


class PageCards(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)

    def add(self, name, text, picture=None):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        if picture:
            (path.parent / "og.png").write_bytes(picture)

    def test_page_with_its_own_card_is_fine(self):
        self.add("help/index.html", markup(SITE + "help/og.png"), png(1200, 630))
        self.assertEqual(page_card_problems(self.root), [])

    def test_general_picture_is_a_problem(self):
        self.add("help/index.html", markup(SITE + "og.png"), png(1200, 630))
        problems = page_card_problems(self.root)
        self.assertEqual(len(problems), 2)
        self.assertIn("help/index.html: og:image must be", problems[0])

    def test_page_without_tags_or_picture_is_a_problem(self):
        self.add("help/index.html", "<!doctype html><title>Help</title>")
        problems = page_card_problems(self.root)
        self.assertIn("help/index.html: no og:title", problems)
        self.assertTrue(any("no card picture help/og.png" in problem for problem in problems))

    def test_picture_of_the_wrong_size_is_a_problem(self):
        self.add("help/index.html", markup(SITE + "help/og.png"), png(640, 400))
        self.assertEqual(page_card_problems(self.root), ["help/index.html: help/og.png must be a 1200x630 PNG"])

    def test_listed_pages_and_the_web_app_may_go_without(self):
        for name in ("index.html", "404.html", "demo/view.html", "demo/app/index.html"):
            self.add(name, "<!doctype html>")
        self.assertEqual(page_card_problems(self.root), [])

    def test_copy_of_the_general_picture_is_a_problem(self):
        self.add("index.html", "<!doctype html>", png(1200, 630))
        self.add("help/index.html", markup(SITE + "help/og.png"), png(1200, 630))
        self.assertEqual(page_card_problems(self.root),
                         ["help/index.html: help/og.png is the same picture as og.png; draw one for this page"])

    def test_second_page_in_a_folder_needs_its_own_picture(self):
        self.add("about.html", markup(SITE + "og.png", SITE + "about.html"), png(1200, 630))
        problems = page_card_problems(self.root)
        self.assertEqual(len(problems), 3)
        self.assertTrue(any("no card picture about-og.png" in problem for problem in problems))
        (self.root / "about-og.png").write_bytes(png(1200, 630) + b"about")
        self.add("about.html", markup(SITE + "about-og.png", SITE + "about.html"))
        self.assertEqual(page_card_problems(self.root), [])

    def test_address_of_another_page_is_a_problem(self):
        self.add("help/index.html", markup(SITE + "help/og.png", SITE), png(1200, 630))
        self.assertEqual(page_card_problems(self.root),
                         [f"help/index.html: og:url must be {SITE}help/, not {SITE}"])

    def test_twitter_text_that_differs_is_a_problem(self):
        text = markup(SITE + "help/og.png").replace("</head>", '<meta name="twitter:title" content="Old title"></head>', 1)
        self.add("help/index.html", text, png(1200, 630))
        self.assertEqual(page_card_problems(self.root), ["help/index.html: twitter:title differs from og:title"])

    def test_this_site(self):
        self.assertEqual(page_card_problems(ROOT), [])


class DesignCards(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.entry = {
            "id": "block",
            "credit": {"licence": "CC0"},
            "card": {"title": "A page", "line": "About one thing.", "credit": "Block by us (CC0)"},
        }
        page = self.root / "demo/d/block/index.html"
        page.parent.mkdir(parents=True)
        page.write_text(markup(SITE + "demo/d/block/og.png"), encoding="utf-8")

    def test_matching_card_is_fine(self):
        self.assertEqual(design_card_problems(self.root, [self.entry]), [])

    def test_design_without_a_card_is_a_problem(self):
        del self.entry["card"]
        problems = design_card_problems(self.root, [self.entry])
        self.assertEqual(len(problems), 1)
        self.assertIn("block: no card", problems[0])

    def test_old_license_on_the_card_is_a_problem(self):
        self.entry["credit"]["licence"] = "MIT"
        problems = design_card_problems(self.root, [self.entry])
        self.assertEqual(len(problems), 1)
        self.assertIn("does not name the license MIT", problems[0])

    def test_page_with_old_text_is_a_problem(self):
        self.entry["card"]["line"] = "About two things."
        problems = design_card_problems(self.root, [self.entry])
        self.assertEqual(len(problems), 1)
        self.assertIn("block: og:description differs", problems[0])

    def test_this_gallery(self):
        entries = json.loads((ROOT / "demo/gallery.json").read_text(encoding="utf-8"))
        self.assertEqual(design_card_problems(ROOT, entries), [])


if __name__ == "__main__":
    unittest.main()
