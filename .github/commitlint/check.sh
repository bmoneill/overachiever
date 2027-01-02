#!/usr/bin/env bash
# Checks commit messages for the Commitlint workflow.
#
# For a pull request (PR_NUMBER is set), it checks the commits from BASE_SHA to
# HEAD_SHA and PR_TITLE. For a push, it checks the commits from BEFORE_SHA to
# AFTER_SHA. COMMITLINT overrides the commitlint executable.
set -euo pipefail

dir=$(dirname "$0")

lint() {
    "${COMMITLINT:-$dir/node_modules/.bin/commitlint}" \
        --config "$dir/commitlint.config.mjs" "$@"
}

# Checks the commits after $1 up to $2, except merge commits.
lint_commits() {
    local commits commit failed=0
    # Not left to commitlint's --from and --to, which fail on an empty range
    # and include merge commits.
    commits=$(git rev-list --no-merges --reverse "$1..$2") || return 1
    for commit in $commits; do
        if ! git log -1 --format=%B "$commit" | lint; then
            echo "Commit $commit does not pass."
            failed=1
        fi
    done
    return "$failed"
}

status=0
if [ -n "${PR_NUMBER:-}" ]; then
    lint_commits "$BASE_SHA" "$HEAD_SHA" || status=1
    # A squash merge uses the title, followed by the number, as the subject.
    printf '%s (#%s)\n' "$PR_TITLE" "$PR_NUMBER" | lint || status=1
elif git cat-file -e "$BEFORE_SHA^{commit}" 2>/dev/null; then
    lint_commits "$BEFORE_SHA" "$AFTER_SHA" || status=1
else
    # A new branch or a forced push, so the old tip is not there to compare.
    lint_commits "$AFTER_SHA~1" "$AFTER_SHA" || status=1
fi
exit "$status"
