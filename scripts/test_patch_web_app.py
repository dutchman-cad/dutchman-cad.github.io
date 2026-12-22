import hashlib
import json
import pathlib
import tempfile
import unittest

from patch_web_app import patch

LINK = '<link rel="modulepreload" href="./app.js" crossorigin="anonymous" integrity="sha384-x">'
HTML = f'<head>\n<script type="module">\nimport init from \'./app.js\';\n</script>\n{LINK}</head>\n'


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Patch(unittest.TestCase):
    def app(self, html, size=True):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        app = pathlib.Path(tmp.name)
        (app / 'index.html').write_text(html)
        entry = {'file': 'index.html', 'sha256': sha(html.encode())}
        if size:
            entry['size'] = len(html.encode())
        files = json.dumps([{'file': 'a.js', 'sha256': 'aa'}, entry], separators=(',', ':'))
        (app / 'build.json').write_text(f'{{"files":{files},"version":"1.2.3-abc"}}')
        (app / 'sw.js').write_text(f'// sw\n/* @build */ const VERSION = "1.2.3-abc", FILES = {files};\n')
        return app

    def test_link_moves_before_the_script_and_the_lists_follow(self):
        for size in (True, False):
            app = self.app(HTML, size)
            self.assertTrue(patch(app))
            html = (app / 'index.html').read_bytes()
            text = html.decode()
            self.assertEqual(text.count(LINK), 1)
            self.assertLess(text.index(LINK), text.index('<script type="module">'))
            build = json.loads((app / 'build.json').read_text())
            entry = build['files'][1]
            self.assertEqual(entry['sha256'], sha(html))
            self.assertEqual(entry.get('size'), len(html) if size else None)
            self.assertRegex(build['version'], r'^1\.2\.3-[0-9a-f]{16}$')
            sw = (app / 'sw.js').read_text()
            self.assertIn(f'VERSION = "{build["version"]}"', sw)
            self.assertIn(sha(html), sw)

    def test_nothing_to_do(self):
        app = self.app(HTML)
        patch(app)
        before = [(app / n).read_bytes() for n in ('index.html', 'build.json', 'sw.js')]
        self.assertFalse(patch(app))
        self.assertEqual(before, [(app / n).read_bytes() for n in ('index.html', 'build.json', 'sw.js')])
        self.assertFalse(patch(self.app('<head></head>')))

    def test_a_list_that_does_not_match_stops_the_bump(self):
        app = self.app(HTML)
        (app / 'sw.js').write_text('nothing')
        with self.assertRaises(SystemExit):
            patch(app)
        self.assertEqual((app / 'index.html').read_text(), HTML)


if __name__ == '__main__':
    unittest.main()
