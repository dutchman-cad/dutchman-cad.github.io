import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).with_name('demo_pr.sh')
BOT = '41898282+github-actions[bot]@users.noreply.github.com'

# Records every call; `pr list` answers from the files the test wrote, through the real --jq filter.
GH = r'''#!/usr/bin/env bash
echo "$*" >>"$FAKE/calls"
[ "$1 $2" = "pr list" ] || { [ "$2" != create ] || echo https://example/pr/new; exit 0; }
file=$FAKE/all.json
case " $* " in *" --head "*) file=$FAKE/head.json ;; esac
while [ "$1" != --jq ]; do shift; done
jq -r "$2" "$file"
'''


def pr(number, ref, author='app/github-actions', fork=False, draft=True):
    return {'url': f'https://example/pr/{number}', 'headRefName': ref, 'author': {'login': author},
            'isCrossRepository': fork, 'isDraft': draft}


@unittest.skipUnless(shutil.which('jq'), 'needs jq')
class DemoPr(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = pathlib.Path(tmp.name)
        self.repo = self.dir / 'repo'
        for d in ('bin', 'repo/scripts', 'repo/demo'):
            (self.dir / d).mkdir(parents=True)
        shutil.copy(SCRIPT, self.repo / 'scripts')
        for name, body in (('gh', GH), ('curl', '#!/bin/sh\necho "x-site-worker: 2"\n')):
            (self.dir / 'bin' / name).write_text(body)
            (self.dir / 'bin' / name).chmod(0o755)
        self.env = dict(os.environ, PATH=f'{self.dir}/bin:{os.environ["PATH"]}', FAKE=str(self.dir),
                        RUNNER_TEMP=str(self.dir), GIT_CONFIG_GLOBAL=os.devnull, VERSION='0.69.1')
        self.git('init', '-q', '--bare', '../origin.git')
        self.git('init', '-q', '-b', 'main')
        self.git('remote', 'add', 'origin', '../origin.git')
        self.commit('start', BOT)
        (self.dir / 'load.log').write_text('ok   a (1 s)\nFAIL b (2 s): boom\n1 design(s) did not load\n')
        self.prs([], [])

    def git(self, *args):
        return subprocess.run(['git', *args], cwd=self.repo, env=self.env, check=True,
                              capture_output=True, text=True).stdout

    def commit(self, message, email):
        (self.repo / 'demo/f').write_text(message)
        self.git('add', 'demo')
        self.git('-c', 'user.name=t', '-c', f'user.email={email}', 'commit', '-qm', message)

    def prs(self, head, everything):
        (self.dir / 'head.json').write_text(json.dumps(head))
        (self.dir / 'all.json').write_text(json.dumps(everything))

    def run_script(self, *args, load='success'):
        done = subprocess.run(['bash', 'scripts/demo_pr.sh', *args], cwd=self.repo, capture_output=True, text=True,
                              env=dict(self.env, LOAD=load, GALLERY='success'))
        calls = (self.dir / 'calls').read_text().splitlines() if (self.dir / 'calls').exists() else []
        return done, [c for c in calls if not c.startswith('pr list')]

    def test_failed_check_creates_one_draft(self):
        done, calls = self.run_script('open', load='failure')
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertEqual(len(calls), 1, calls)
        self.assertTrue(calls[0].startswith('pr create --draft --base main --head demo-solidcraft-0.69.1 '), calls)
        self.assertIn('FAIL b (2 s): boom', (self.dir / 'body.md').read_text())

    def test_failed_check_again_updates_the_draft(self):
        self.run_script('open', load='failure')
        (self.dir / 'calls').unlink()
        self.git('checkout', '-q', 'main')
        self.prs([pr(1, 'demo-solidcraft-0.69.1')], [])
        done, calls = self.run_script('open', load='failure')
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertEqual([c.split(' --')[0] for c in calls], ['pr edit https://example/pr/1'])

    def test_passing_check_readies_and_merges_the_draft(self):
        self.prs([pr(1, 'demo-solidcraft-0.69.1')], [])
        done, calls = self.run_script('open')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([c.split()[1] for c in calls], ['edit', 'ready', 'merge'])

    def test_passing_check_without_a_draft_creates_and_merges(self):
        done, calls = self.run_script('open')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn('--draft', calls[0])
        self.assertEqual(calls[1], 'pr merge https://example/pr/new --squash --delete-branch')

    def test_a_commit_added_by_hand_is_kept(self):
        self.git('checkout', '-qb', 'demo-solidcraft-0.69.1')
        self.commit('fix by hand', 'someone@example.com')
        self.git('push', '-q', 'origin', 'demo-solidcraft-0.69.1')
        tip = self.git('rev-parse', 'HEAD')
        self.git('checkout', '-q', 'main')
        done, calls = self.run_script('open')
        self.assertEqual(done.returncode, 1)
        self.assertEqual(calls, [])
        self.assertEqual(self.git('ls-remote', 'origin', 'demo-solidcraft-0.69.1').split()[0], tip.strip())

    def test_close_takes_only_its_own_superseded_pull_requests(self):
        self.prs([], [pr(1, 'demo-solidcraft-0.69.1-50950905018'), pr(2, 'demo-solidcraft-0.68.0'),
                      pr(3, 'demo-solidcraft-0.70.0'), pr(4, 'demo-solidcraft-0.9.0'),
                      pr(5, 'demo-solidcraft-0.66.0', author='someone'),
                      pr(6, 'demo-solidcraft-0.66.0', fork=True), pr(7, 'other-0.1.0')])
        done, calls = self.run_script('close', '0.69.1')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([c.split()[2].rsplit('/', 1)[1] for c in calls], ['1', '2', '4'])


if __name__ == '__main__':
    unittest.main()
