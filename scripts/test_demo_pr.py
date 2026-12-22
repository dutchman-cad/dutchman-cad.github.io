import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).with_name('demo_pr.sh')
BOT = '41898282+github-actions[bot]@users.noreply.github.com'

# Records every call; `pr list` and `api` answer from the files the test wrote, through the real --jq filter.
GH = r'''#!/usr/bin/env bash
echo "$*" >>"$FAKE/calls"
if [ "$1" = api ]; then
  number=${2%/commits}
  file=$FAKE/commits-${number##*/}.json
  [ -f "$file" ] || file=$FAKE/commits.json
  while [ "$1" != --jq ]; do shift; done
  exec jq -r "$2" "$file"
fi
[ "$1 $2" = "pr list" ] || { [ "$2" != create ] || echo https://example/pr/new; exit 0; }
file=$FAKE/all.json
case " $* " in *" --head "*) file=$FAKE/head.json ;; esac
while [ "$1" != --jq ]; do shift; done
jq -r "$2" "$file"
'''

# The real git, except where a test asks for a failing lookup or a branch that moves under the push.
GIT = r'''#!/usr/bin/env bash
[ "$1" != ls-remote ] || [ ! -e "$FAKE/offline" ] || exit 128
if [ "$1" = push ] && [ -e "$FAKE/race" ]; then
  "$REAL_GIT" --git-dir="$FAKE/origin.git" update-ref "refs/heads/demo-solidcraft-0.69.1" "$(cat "$FAKE/race")"
fi
exec "$REAL_GIT" "$@"
'''


def commit(author=BOT, committer=BOT):
    return {'commit': {'author': {'email': author}, 'committer': {'email': committer}}}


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
        for name, body in (('gh', GH), ('git', GIT), ('curl', '#!/bin/sh\necho "x-site-worker: 2"\n')):
            (self.dir / 'bin' / name).write_text(body)
            (self.dir / 'bin' / name).chmod(0o755)
        self.env = dict(os.environ, PATH=f'{self.dir}/bin:{os.environ["PATH"]}', FAKE=str(self.dir),
                        RUNNER_TEMP=str(self.dir), GIT_CONFIG_GLOBAL=os.devnull, VERSION='0.69.1', REAL_GIT=shutil.which('git'))
        self.git('init', '-q', '--bare', '../origin.git')
        self.git('init', '-q', '-b', 'main')
        self.git('remote', 'add', 'origin', '../origin.git')
        self.commit('start', BOT)
        (self.dir / 'load.log').write_text('ok   a (1 s)\nFAIL b (2 s): boom\n1 design(s) did not load\n')
        self.prs([], [])
        self.commits([commit()])

    def commits(self, commits, number=''):
        name = f'commits-{number}.json' if number else 'commits.json'
        (self.dir / name).write_text(json.dumps(commits))

    def draft_branch(self, author=BOT, committer=BOT):
        """Pushes the version's branch with one commit, returns its sha, and goes back to main."""
        self.git('checkout', '-qb', 'demo-solidcraft-0.69.1')
        (self.repo / 'demo/f').write_text('earlier run')
        self.git('add', 'demo')
        subprocess.run(['git', 'commit', '-qm', 'earlier'], cwd=self.repo, check=True, capture_output=True,
                       env=dict(self.env, GIT_AUTHOR_NAME='a', GIT_AUTHOR_EMAIL=author,
                                GIT_COMMITTER_NAME='c', GIT_COMMITTER_EMAIL=committer))
        self.git('push', '-q', 'origin', 'demo-solidcraft-0.69.1')
        sha = self.git('rev-parse', 'HEAD').strip()
        self.git('checkout', '-q', 'main')
        self.git('branch', '-qD', 'demo-solidcraft-0.69.1')
        return sha

    def remote_tip(self):
        return self.git('ls-remote', 'origin', 'demo-solidcraft-0.69.1').split()[0]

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
        return done, [c for c in calls if not c.startswith(('pr list', 'api '))]

    def test_failed_check_creates_one_draft(self):
        done, calls = self.run_script('open', load='failure')
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertEqual(len(calls), 1, calls)
        self.assertTrue(calls[0].startswith('pr create --draft --base main --head demo-solidcraft-0.69.1 '), calls)
        self.assertIn('FAIL b (2 s): boom', (self.dir / 'body.md').read_text())

    def test_a_failed_gallery_check_makes_a_draft(self):
        done = subprocess.run(['bash', 'scripts/demo_pr.sh', 'open'], cwd=self.repo, capture_output=True,
                              env=dict(self.env, LOAD='success', GALLERY='failure'))
        calls = (self.dir / 'calls').read_text()
        self.assertEqual(done.returncode, 1)
        self.assertIn('pr create --draft ', calls)
        self.assertNotIn('pr merge', calls)

    def test_failed_check_again_updates_the_branch_and_the_draft(self):
        old = self.draft_branch()
        self.prs([pr(1, 'demo-solidcraft-0.69.1')], [pr(1, 'demo-solidcraft-0.69.1')])
        done, calls = self.run_script('open', load='failure')
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertNotEqual(self.remote_tip(), old)
        self.assertEqual(self.remote_tip(), self.git('rev-parse', 'HEAD').strip())
        # Only the edit: the version's own pull request is not closed as superseded.
        self.assertEqual([c.split(' --')[0] for c in calls], ['pr edit https://example/pr/1'])

    def test_failed_check_turns_a_ready_pull_request_back_into_a_draft(self):
        self.prs([pr(1, 'demo-solidcraft-0.69.1', draft=False)], [])
        done, calls = self.run_script('open', load='failure')
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertEqual(calls[1:], ['pr ready https://example/pr/1 --undo'])

    def test_passing_check_readies_and_merges_the_draft(self):
        self.prs([pr(1, 'demo-solidcraft-0.69.1')], [])
        done, calls = self.run_script('open')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([c.split()[1] for c in calls], ['edit', 'ready', 'merge'])
        self.assertTrue(calls[-1].endswith(f'--match-head-commit {self.remote_tip()}'), calls)

    def test_passing_check_without_a_draft_creates_and_merges(self):
        done, calls = self.run_script('open')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn('--draft', calls[0])
        self.assertEqual(calls[1], 'pr merge https://example/pr/new --squash --delete-branch '
                                   f'--match-head-commit {self.remote_tip()}')

    def test_a_forks_pull_request_of_the_same_branch_name_is_not_ours(self):
        self.prs([pr(9, 'demo-solidcraft-0.69.1', fork=True)], [])
        done, calls = self.run_script('open')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(calls[0].startswith('pr create '), calls)
        self.assertFalse([c for c in calls if 'pr/9' in c])

    def assert_left_alone(self, tip):
        done, calls = self.run_script('open')
        self.assertNotEqual(done.returncode, 0)
        self.assertEqual(calls, [])
        self.assertEqual(self.remote_tip(), tip)

    def test_a_commit_added_by_hand_is_kept(self):
        self.assert_left_alone(self.draft_branch('someone@example.com', 'someone@example.com'))

    def test_a_commit_amended_or_rebased_by_hand_is_kept(self):
        self.assert_left_alone(self.draft_branch(committer='someone@example.com'))

    def test_a_commit_written_by_hand_is_kept(self):
        self.assert_left_alone(self.draft_branch(author='someone@example.com'))

    def test_a_failed_branch_lookup_stops_the_run(self):
        tip = self.draft_branch()
        (self.dir / 'offline').touch()
        done, calls = self.run_script('open')
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('could not look up', done.stderr)
        self.assertEqual(calls, [])
        (self.dir / 'offline').unlink()
        self.assertEqual(self.remote_tip(), tip)

    def move_during_push(self):
        """A commit that lands on the branch between the script's lookup and its push."""
        self.git('checkout', '-qb', 'late')
        self.commit('landed meanwhile', 'someone@example.com')
        self.git('push', '-q', 'origin', 'late')
        sha = self.git('rev-parse', 'HEAD').strip()
        self.git('checkout', '-q', 'main')
        (self.dir / 'race').write_text(sha)
        return sha

    def test_a_branch_that_moves_before_the_push_is_not_overwritten(self):
        self.draft_branch()
        self.assert_left_alone(self.move_during_push())

    def test_a_branch_that_appears_before_the_push_is_not_overwritten(self):
        self.assert_left_alone(self.move_during_push())

    def test_close_takes_only_its_own_superseded_pull_requests(self):
        self.prs([], [pr(1, 'demo-solidcraft-0.69.1-50950905018'), pr(2, 'demo-solidcraft-0.68.0'),
                      pr(3, 'demo-solidcraft-0.70.0'), pr(4, 'demo-solidcraft-0.9.0'),
                      pr(5, 'demo-solidcraft-0.66.0', author='someone'),
                      pr(6, 'demo-solidcraft-0.66.0', fork=True), pr(7, 'other-0.1.0')])
        done, calls = self.run_script('close', '0.69.1')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(calls, [f'pr close https://example/pr/{n} --delete-branch --comment '
                                 'Superseded: SolidCraft 0.69.1 replaces this update.' for n in (1, 2, 4)])

    def test_close_leaves_a_pull_request_with_a_commit_by_hand(self):
        self.prs([], [pr(n, f'demo-solidcraft-0.6{n}.0') for n in range(1, 6)])
        self.commits([commit(), commit('someone@example.com', 'someone@example.com')], 1)
        self.commits([commit(committer='someone@example.com'), commit()], 2)
        self.commits([commit(author='someone@example.com')], 3)
        self.commits([], 4)
        done, calls = self.run_script('close', '0.69.1')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([c.split()[2] for c in calls], ['https://example/pr/5'])
        self.assertEqual(done.stdout.count('::warning::'), 4)

    def test_close_leaves_a_pull_request_whose_commits_cannot_be_read(self):
        self.prs([], [pr(1, 'demo-solidcraft-0.68.0')])
        (self.dir / 'commits.json').write_text('not json')
        done, calls = self.run_script('close', '0.69.1')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(calls, [])

if __name__ == '__main__':
    unittest.main()
