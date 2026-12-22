#!/usr/bin/env bash
# The pull request for a new SolidCraft web app (.github/workflows/solidcraft-demo.yml): one per
# version, on branch demo-solidcraft-<version>, updated by every later run.
#
#   demo_pr.sh open            commit demo/, open or update the pull request, merge it if the checks
#                              passed (env: VERSION, LOAD, GALLERY, RUNNER_TEMP holding load.log)
#   demo_pr.sh close VERSION   close the workflow's pull requests for VERSION and older (superseded)
set -euo pipefail
cd "$(dirname "$0")/.."
bot=41898282+github-actions[bot]@users.noreply.github.com

# Whether every commit of pull request $1 was both written and committed by the workflow.
only_bot_commits() {
  local commits line
  commits=$(gh api "repos/{owner}/{repo}/pulls/$1/commits" --paginate \
    --jq '.[] | "\(.commit.author.email) \(.commit.committer.email)"') || return 1
  while read -r line; do
    [ "$line" = "$bot $bot" ] || return 1
  done <<<"$commits"
}

# Closes this repository's own demo pull requests for versions up to $1, except branch $2. One with a
# commit added by hand stays open, and so does its branch.
close_superseded() {
  local limit=$1 keep=${2:-} url ref v list
  list=$(gh pr list --state open --limit 200 --json url,headRefName,isCrossRepository,author \
    --jq '.[] | select((.isCrossRepository | not) and .author.login == "app/github-actions") | "\(.url) \(.headRefName)"')
  while read -r url ref; do
    case $ref in demo-solidcraft-*) ;; *) continue ;; esac
    [ "$ref" != "$keep" ] || continue
    v=${ref#demo-solidcraft-}
    v=${v%%-*} # branches from before one-per-version end in a run id
    [ "$(printf '%s\n%s\n' "$v" "$limit" | sort -V | tail -1)" = "$limit" ] || continue
    if ! only_bot_commits "${url##*/}"; then
      echo "::warning::$url has commits that are not the workflow's (or they could not be read); left open"
      continue
    fi
    gh pr close "$url" --delete-branch --comment "Superseded: SolidCraft $limit replaces this update." ||
      echo "::warning::could not close $url"
  done <<<"$list"
}

open_pr() {
  local branch="demo-solidcraft-$VERSION" title body="$RUNNER_TEMP/body.md" found url= draft= passed=
  local ref="refs/heads/$branch" remote sha= status=0
  # A commit someone added to the draft, or amended or rebased (a fix by hand), is not overwritten.
  remote=$(git ls-remote --exit-code origin "$ref") || status=$?
  case $status in
    0) sha=${remote%%[[:space:]]*} ;;
    2) ;; # no such branch
    *) echo "::error::could not look up $branch" >&2; return 1 ;;
  esac
  if [ -n "$sha" ]; then
    git fetch --quiet --depth 1 origin "$ref"
    if [ "$(git log -1 --format='%ae %ce' "$sha")" != "$bot $bot" ]; then
      echo "::warning::$branch has a commit that is not the workflow's; left as it is"
      return 1
    fi
  fi
  git config user.name "github-actions[bot]"
  git config user.email "$bot"
  git checkout -q -B "$branch"
  git add demo
  git commit -q --allow-empty -m "Demo: SolidCraft $VERSION web app"
  # Only over the commit looked at above (an empty sha: the branch must still not exist).
  git push --force-with-lease="$ref:$sha" origin "$branch"

  if [ "$LOAD" = success ] && [ "$GALLERY" = success ]; then
    passed=1
    title="Demo: SolidCraft $VERSION web app"
    printf 'Replaces demo/app with solidcraft-web-%s.zip; its .wasm is the release asset web-%s (demo/app/wasm-asset.json). All embedded designs except the heavy ones opened in it (scripts/check_demo_load.mjs); gallery check passed.\n' "$VERSION" "$VERSION" >"$body"
  else
    title="Demo: SolidCraft $VERSION web app (checks failed)"
    {
      printf 'The SolidCraft %s web app did not pass its checks, so this is a draft and is not merged.\n\n```\n' "$VERSION"
      grep -E '^(FAIL|[0-9]+ design)' "$RUNNER_TEMP/load.log" || true
      printf 'gallery check: %s\n```\n' "$GALLERY"
    } >"$body"
  fi
  found=$(gh pr list --head "$branch" --base main --state open --json url,isDraft,isCrossRepository \
    --jq '.[] | select(.isCrossRepository | not) | "\(.url) \(.isDraft)"')
  read -r url draft <<<"$found" || true
  if [ -z "$url" ]; then
    local as_draft=(--draft)
    if [ -n "$passed" ]; then as_draft=(); fi
    url=$(gh pr create "${as_draft[@]}" --base main --head "$branch" --title "$title" --body-file "$body")
  else
    gh pr edit "$url" --title "$title" --body-file "$body"
    if [ -n "$passed" ] && [ "$draft" = true ]; then gh pr ready "$url"; fi
    if [ -z "$passed" ] && [ "$draft" = false ]; then gh pr ready "$url" --undo; fi
  fi
  close_superseded "$VERSION" "$branch"
  [ -n "$passed" ] || return 1
  # The live site serves the .wasm through the Cloudflare Worker; merge only once it is deployed with that route.
  if curl -fsSI https://dutchmancad.xyz/demo/ | grep -qi '^x-site-worker: 2'; then
    gh pr merge "$url" --squash --delete-branch --match-head-commit "$(git rev-parse HEAD)"
  else
    echo "::warning::the dutchmancad.xyz Worker does not serve the web app's .wasm yet (see .worker/README.md); left $url open"
  fi
}

case ${1:-} in
  open) open_pr ;;
  close) close_superseded "$2" ;;
  *) echo "usage: demo_pr.sh open | close VERSION" >&2; exit 2 ;;
esac
