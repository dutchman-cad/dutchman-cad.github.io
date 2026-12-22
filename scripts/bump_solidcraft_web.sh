#!/usr/bin/env bash
# Replaces demo/app with the web build of the current SolidCraft release when it is newer.
# The .wasm stays out of git (over GitHub's 100 MB limit): it is unpacked next to the rest (for
# the load check), ignored by git, and demo/app/wasm-asset.json names the release asset that holds it
# (tag web-<version> on this repository; scripts/upload_wasm_asset.sh uploads it).
# Prints the new version on stdout when it changed, nothing when the demo is current.
set -euo pipefail
cd "$(dirname "$0")/.."
# The current release, by the rule in scripts/solidcraft_current.py: the newest unflagged release's notes
# may say "X stays the current release"; a prerelease-flagged release is skipped; a newer release
# GitHub marks Latest wins (an announced release is current). A failed Latest lookup falls back to the notes.
marked=$(gh api "repos/tangency-labs/solidcraft/releases/latest" --jq .tag_name 2>/dev/null || true)
latest=$(gh api "repos/tangency-labs/solidcraft/releases?per_page=30" | python3 scripts/solidcraft_current.py $marked)
[ -n "$latest" ] || { echo "no promoted SolidCraft release found" >&2; exit 1; }
# demo/solidcraft-hold.json lists releases the demo must not take (a broken web app); the demo
# stays on its current version until a release outside that list is current.
if python3 -c 'import json,sys; sys.exit(0 if sys.argv[1] in json.load(open("demo/solidcraft-hold.json")).get("skip", []) else 1)' "$latest" 2>/dev/null; then
  echo "SolidCraft $latest is held (demo/solidcraft-hold.json); the demo stays where it is" >&2
  exit 0
fi
current=${FAKE_CURRENT:-$(python3 -c "import json;print(json.load(open('demo/app/build.json'))['version'].split('-')[0])")}
newest=$(printf '%s\n%s\n' "$current" "$latest" | sort -V | tail -1)
# FAKE_CURRENT (a test run) pretends the demo is on that older version.
if [ -z "${FAKE_CURRENT:-}" ] && [ "$newest" = "$current" ]; then exit 0; fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
gh release download "v$latest" -R tangency-labs/solidcraft -p "solidcraft-web-$latest.zip" -D "$tmp"
unzip -q "$tmp/solidcraft-web-$latest.zip" -d "$tmp/x"
rm -rf demo/app
cp -r "$tmp/x/solidcraft-web-$latest" demo/app
# Load-order fix for index.html, with build.json and sw.js kept matching (see the script).
python3 scripts/patch_web_app.py demo/app
python3 - "$latest" <<'PY'
import json, sys, glob, os
v = sys.argv[1]
build = json.load(open('demo/app/build.json'))
wasm = [f for f in build['files'] if f['file'].endswith('.wasm')]
assert len(wasm) == 1, 'expected one .wasm in build.json'
name = wasm[0]['file']
json.dump({'file': name, 'version': v, 'sha256': wasm[0]['sha256'], 'size': os.path.getsize('demo/app/' + name),
           'url': f'https://github.com/dutchman-cad/dutchman-cad.github.io/releases/download/web-{v}/{name}'},
          open('demo/app/wasm-asset.json', 'w'), indent=1)
open('demo/app/wasm-asset.json', 'a').write('\n')
PY
sed -i "s/SolidCraft [0-9][0-9.]*'s \`solidcraft-web-[0-9][0-9.]*\.zip/SolidCraft $latest's \`solidcraft-web-$latest.zip/" demo/README.md
echo "$latest"
