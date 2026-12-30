"""Find pages without their own social card. check_gallery.py runs this check."""
import hashlib
from html.parser import HTMLParser
import struct

SITE = "https://dutchmancad.xyz/"
# Pages that may use the general og.png, or go without a picture.
GENERAL_PICTURE = {
    "index.html",  # the home page: the general picture is its card
    "404.html",
    "view.html",  # shows one image from a link; not indexed
    "demo/view.html",  # one page for every design; share demo/d/<id>/ instead
    "og-card.html",  # the source of the general picture, not a page
}
# SolidCraft's web app, unpacked as released and never edited here.
NOT_OURS = "demo/app/"
REQUIRED = ("og:title", "og:description", "og:image:alt")


class _Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = {}

    def handle_starttag(self, tag, attrs):
        if tag == "meta":
            attrs = dict(attrs)
            name = attrs.get("property") or attrs.get("name")
            if name:
                self.tags.setdefault(name, attrs.get("content") or "")


def page_tags(path):
    """The page's meta tags by property or name; the first of each counts."""
    parser = _Tags()
    parser.feed(path.read_text(encoding="utf-8"))
    return parser.tags


def png_size(path):
    with path.open("rb") as stream:
        header = stream.read(24)
    if len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", header[16:24])


def design_card_problems(root, entries):
    """Designs without a card, and cards that no longer say what the gallery says."""
    problems = []
    for entry in entries:
        name, card = entry.get("id", "?"), entry.get("card")
        if not isinstance(card, dict):
            problems.append(f"{name}: no card, so a shared link shows no picture of this design; see demo/README.md")
            continue
        licence = entry.get("credit", {}).get("licence")
        if licence and licence not in card.get("credit", ""):
            problems.append(f"{name}: the card's credit does not name the license {licence}; correct it and draw the card again")
        page = root / "demo" / "d" / name / "index.html"
        if not page.is_file():
            continue  # check_gallery.py reports it
        tags = page_tags(page)
        for tag, key in (("og:title", "title"), ("og:description", "line")):
            if tags.get(tag) != card.get(key):
                problems.append(f"{name}: {tag} differs from the card's {key} in gallery.json; draw the card again")
    return problems


def page_card_problems(root):
    problems = []
    general = root / "og.png"
    pictures = {hashlib.sha256(general.read_bytes()).digest(): "og.png"} if general.is_file() else {}
    for path in sorted(root.rglob("*.html")):
        relative = path.relative_to(root)
        name = relative.as_posix()
        if (name in GENERAL_PICTURE or name.startswith(NOT_OURS)
                or any(part.startswith(".") or part == "node_modules" for part in relative.parts)):
            continue
        tags = page_tags(path)
        for key in REQUIRED:
            if not tags.get(key, "").strip():
                problems.append(f"{name}: no {key}")
        for key in ("title", "description", "image:alt"):
            if tags.get("twitter:" + key, tags.get("og:" + key)) != tags.get("og:" + key):
                problems.append(f"{name}: twitter:{key} differs from og:{key}")
        # Pages in one folder each need their own picture, so only index.html may use og.png.
        index = relative.name == "index.html"
        picture = (relative.parent / ("og.png" if index else relative.stem + "-og.png")).as_posix()
        for key, wanted in (
            ("og:url", SITE + (name.removesuffix("index.html") if index else name)),
            ("og:image", SITE + picture),
            ("og:image:width", "1200"),
            ("og:image:height", "630"),
            ("twitter:card", "summary_large_image"),
            ("twitter:image", SITE + picture),
        ):
            if tags.get(key) != wanted:
                problems.append(f"{name}: {key} must be {wanted}, not {tags.get(key) or 'missing'}")
        image = root / picture
        if not image.is_file():
            problems.append(f"{name}: no card picture {picture}; draw one with scripts/make_design_cards.py")
            continue
        if png_size(image) != (1200, 630):
            problems.append(f"{name}: {picture} must be a 1200x630 PNG")
        same = pictures.setdefault(hashlib.sha256(image.read_bytes()).digest(), picture)
        if same != picture:
            problems.append(f"{name}: {picture} is the same picture as {same}; draw one for this page")
    return problems
