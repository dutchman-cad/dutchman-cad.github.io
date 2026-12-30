#!/usr/bin/env python3
"""Check demo/gallery.json: every entry is complete and every file it names exists."""
import json
import struct
import sys
from pathlib import Path

from check_page_cards import design_card_problems, page_card_problems

root = Path(__file__).resolve().parent.parent
demo = root / "demo"
entries = json.loads((demo / "gallery.json").read_text(encoding="utf-8"))
problems = []
ids = [entry.get("id") for entry in entries]
if len(ids) != len(set(ids)):
    problems.append("duplicate ids")
for entry in entries:
    name = entry.get("id", "?")
    for key in ("id", "title", "source_app", "what", "stats", "thumb", "credit"):
        if not entry.get(key):
            problems.append(f"{name}: missing {key}")
    credit = entry.get("credit", {})
    for key in ("author", "licence", "link"):
        if not credit.get(key):
            problems.append(f"{name}: credit has no {key}")
    if not (root / entry.get("thumb", "missing")).is_file():
        problems.append(f"{name}: no thumbnail {entry.get('thumb')}")
    if "card" in entry:
        card = entry["card"]
        for key in ("title", "line", "credit"):
            if not isinstance(card, dict) or not card.get(key):
                problems.append(f"{name}: card has no {key}")
        directory = demo / "d" / name
        if not (directory / "index.html").is_file():
            problems.append(f"{name}: no card page demo/d/{name}/index.html")
        image = directory / "og.png"
        if not image.is_file():
            problems.append(f"{name}: no card image demo/d/{name}/og.png")
        else:
            with image.open("rb") as stream:
                header = stream.read(24)
            if (len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n"
                    or header[12:16] != b"IHDR"):
                problems.append(f"{name}: card image is not a PNG")
            elif struct.unpack(">II", header[16:24]) != (1200, 630):
                problems.append(f"{name}: card image must be 1200x630")
    design = entry.get("design")
    if design:
        if not (demo / design).is_file():
            problems.append(f"{name}: no design {design}")
        elif (demo / design).stat().st_size > 5_000_000:
            heavy = entry.get("heavy", {})
            if not all(heavy.get(key) for key in ("size", "bodies", "seconds")):
                problems.append(f"{name}: over 5 MB without heavy size, bodies, and seconds")
    elif not entry.get("download", {}).get("size"):
        problems.append(f"{name}: neither a design nor a download")
for page in ("index.html", "view.html", "gallery.css"):
    if not (demo / page).is_file():
        problems.append(f"no demo/{page}")
app = demo / "app"
for needed in ("index.html", "LICENSE-MIT", "LICENSE-APACHE", "NOTICE"):
    if not (app / needed).is_file():
        problems.append(f"no demo/app/{needed}")
# The .wasm is over GitHub's file limit: a release asset, named by wasm-asset.json (also built from build.json's hash).
try:
    asset = json.loads((app / "wasm-asset.json").read_text())
    listed = {f["file"]: f["sha256"] for f in json.loads((app / "build.json").read_text())["files"]}
    if listed.get(asset["file"]) != asset["sha256"]:
        problems.append("demo/app/wasm-asset.json does not match build.json")
    if not str(asset["url"]).endswith("/" + asset["file"]) or "/releases/download/web-" not in asset["url"]:
        problems.append("demo/app/wasm-asset.json: url is not a web-<version> release asset")
except (OSError, ValueError, KeyError):
    problems.append("no demo/app/wasm-asset.json")
problems.extend(design_card_problems(root, entries))
problems.extend(page_card_problems(root))
for problem in problems:
    print(problem)
print(f"{len(entries)} gallery entries, {len(problems)} problems")
sys.exit(1 if problems else 0)
