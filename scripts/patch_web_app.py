#!/usr/bin/env python3
"""Adjusts the SolidCraft web app after it is unpacked into demo/app (bump_solidcraft_web.sh).

index.html lists a `modulepreload` link (with `integrity`) after the inline module script that imports
the same file. When the import is requested first, Chromium rejects the link: "previously requested
with different integrity metadata", and the import is not checked against the hash. We move the link
in front of the script. build.json and sw.js list index.html's size and SHA-256 (the service worker
rejects a file that differs), so both are updated, under a new build version.

Usage: patch_web_app.py [APP_DIR]. Does nothing when the links already come first or there are none.
Fails when the page has a modulepreload link it cannot put before every module script.
"""
import hashlib
import json
import pathlib
import re
import sys

# A whole tag, with any attributes; a ">" inside a quoted value does not end it.
TAG = r"""<%s\b(?:[^>"']|"[^"]*"|'[^']*')*>"""
LINK = re.compile(TAG % 'link', re.I)
SCRIPT = re.compile(TAG % 'script', re.I)
PRELOAD = re.compile(r"""(?<![\w-])rel\s*=\s*["']?modulepreload(?![\w-])""", re.I)
MODULE = re.compile(r"""(?<![\w-])type\s*=\s*["']?module(?![\w-])""", re.I)


def tags(html):
    """The modulepreload links and the module scripts outside comments, as matches in `html`."""
    bare = re.sub(r'<!--.*?-->', lambda m: ' ' * len(m[0]), html, flags=re.S)
    links = [m for m in LINK.finditer(bare) if PRELOAD.search(m[0])]
    return links, [m for m in SCRIPT.finditer(bare) if MODULE.search(m[0])]


def reorder(html):
    """The page with every modulepreload link before the first module script."""
    links, scripts = tags(html)
    if not links:
        return html
    if not scripts:
        raise SystemExit('patch_web_app: index.html has a modulepreload link but no module script was found')
    first = scripts[0].start()
    late = [m for m in links if m.start() > first]
    if not late:
        return html
    for m in reversed(late):
        html = html[:m.start()] + html[m.end():]
    html = html[:first] + ''.join(m[0] + '\n' for m in late) + html[first:]
    links, scripts = tags(html)
    if any(m.start() > scripts[0].start() for m in links):
        raise SystemExit('patch_web_app: a modulepreload link still follows a module script')
    return html


def relist(text, old, new):
    """build.json or sw.js with index.html's SHA-256 (and size, when listed) replaced."""
    entry = re.compile(r'(\{"file":"index\.html","sha256":")' + old['sha256'] + r'("(?:,"size":)?)(\d*)')
    text, count = entry.subn(lambda m: m[1] + new['sha256'] + m[2] + (str(new['size']) if m[3] else ''), text)
    if count != 1:
        raise SystemExit('patch_web_app: index.html is not listed as expected')
    return text


def patch(app):
    """Patches the app in `app`; returns whether anything changed."""
    index = app / 'index.html'
    before = index.read_bytes()
    after = reorder(before.decode()).encode()
    if after == before:
        return False
    build_text = (app / 'build.json').read_text()
    version = json.loads(build_text)['version']
    old = {'sha256': hashlib.sha256(before).hexdigest()}
    new = {'sha256': hashlib.sha256(after).hexdigest(), 'size': len(after)}
    # "<release>-<hash>": a new hash, so a browser never takes this build for the unpatched one.
    renamed = version.split('-')[0] + '-' + hashlib.sha256(f'{version} {new["sha256"]}'.encode()).hexdigest()[:16]
    changed = {}
    for name in ('build.json', 'sw.js'):
        text = relist((app / name).read_text(), old, new)
        if text.count(f'"{version}"') != 1:
            raise SystemExit(f'patch_web_app: {name} does not name build {version} once')
        changed[name] = text.replace(f'"{version}"', f'"{renamed}"')
    for name, text in changed.items():
        (app / name).write_text(text)
    index.write_bytes(after)
    return True


if __name__ == '__main__':
    patch(pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else 'demo/app'))
