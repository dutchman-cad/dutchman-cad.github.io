import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest
import zipfile

SCRIPTS = pathlib.Path(__file__).parent
LINK = '<link rel="modulepreload" href="./app.js">'

# Answers as the release the test built: the latest tag, the release list, and the download.
GH = r'''#!/usr/bin/env bash
case "$*" in
  *releases/latest*) echo v9.9.9 ;;
  api*) echo '[{"tag_name":"v9.9.9","body":"","prerelease":false,"draft":false}]' ;;
  "release download"*) while [ "$1" != -D ]; do shift; done; cp "$FAKE/web.zip" "$2/solidcraft-web-9.9.9.zip" ;;
esac
'''


@unittest.skipUnless(shutil.which('unzip'), 'needs unzip')
class Bump(unittest.TestCase):
    def test_the_bumped_app_is_patched(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        top = pathlib.Path(tmp.name)
        for d in ('bin', 'repo/scripts', 'repo/demo/app'):
            (top / d).mkdir(parents=True)
        for name in ('bump_solidcraft_web.sh', 'solidcraft_current.py', 'patch_web_app.py'):
            shutil.copy(SCRIPTS / name, top / 'repo/scripts')
        (top / 'repo/demo/app/build.json').write_text('{"files":[],"version":"1.0.0-a"}')
        (top / 'repo/demo/README.md').write_text('')
        (top / 'bin/gh').write_text(GH)
        (top / 'bin/gh').chmod(0o755)
        html = f'<script type="module"></script>{LINK}'
        files = json.dumps([{'file': 'index.html', 'sha256': hashlib.sha256(html.encode()).hexdigest()},
                            {'file': 'app.wasm', 'sha256': 'bb'}], separators=(',', ':'))
        with zipfile.ZipFile(top / 'web.zip', 'w') as z:
            for name, text in (('index.html', html), ('app.wasm', 'w'),
                               ('build.json', f'{{"files":{files},"version":"9.9.9-a"}}'),
                               ('sw.js', f'const VERSION = "9.9.9-a", FILES = {files};')):
                z.writestr('solidcraft-web-9.9.9/' + name, text)
        env = dict(os.environ, PATH=f'{top}/bin:{os.environ["PATH"]}', FAKE=str(top))
        env.pop('FAKE_CURRENT', None)
        done = subprocess.run(['bash', 'scripts/bump_solidcraft_web.sh'], cwd=top / 'repo', env=env,
                              capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout), (0, '9.9.9\n'), done.stderr)
        self.assertEqual((top / 'repo/demo/app/index.html').read_text(),
                         f'{LINK}\n<script type="module"></script>')


if __name__ == '__main__':
    unittest.main()
