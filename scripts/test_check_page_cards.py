import struct
import tempfile
import unittest
from pathlib import Path

from check_page_cards import SITE, page_card_problems

ROOT = Path(__file__).resolve().parent.parent


def markup(image):
    return f'''<!doctype html><html><head>
<meta property="og:title" content="A page"><meta property="og:description" content="About one thing.">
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

    def test_this_site(self):
        self.assertEqual(page_card_problems(ROOT), [])


if __name__ == "__main__":
    unittest.main()
