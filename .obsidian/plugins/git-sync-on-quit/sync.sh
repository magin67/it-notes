#!/bin/sh
# Runs from the vault folder. Keep device status outside the tracked files.
set -eu
gitdir=$(git rev-parse --absolute-git-dir)
status="$gitdir/obsidian-quit-status"
lock="$gitdir/obsidian-quit.lock"
if ! mkdir "$lock" 2>/dev/null; then
    # Another close may still be syncing, or Windows interrupted it.
    if test -z "$(find "$lock" -maxdepth 0 -mmin +10 -print)"; then exit 0; fi
    rmdir "$lock"
    mkdir "$lock"
fi
trap 'rmdir "$lock"' EXIT
phase() { printf '%s\n' "$1" > "$status"; }
phase checking
# Give Obsidian time to finish writing files and release its Git queue.
sleep 1
branch=$(git symbolic-ref --short HEAD)
test "$(git rev-parse --abbrev-ref '@{u}')" = "origin/$branch"
for f in index.lock MERGE_HEAD REBASE_HEAD CHERRY_PICK_HEAD REVERT_HEAD rebase-merge rebase-apply sequencer; do
    test ! -e "$gitdir/$f"
done
test -z "$(git ls-files -u)"
test ! -f conflict-files-obsidian-git.md
# A vault can be a subdirectory of a larger project.
if test -n "$(git rev-parse --show-prefix)"; then
    git diff --cached --quiet -- ':/' ':!./*'
fi
phase commit
git add -A -- .
if ! git diff --cached --quiet -- .; then
    git commit -q -m "vault backup: $(date '+%Y-%m-%d %H:%M:%S')"
fi
phase fetch
git fetch -q --no-tags origin "refs/heads/$branch"
test "$(git symbolic-ref --short HEAD)" = "$branch"
phase merge
if ! git merge-base --is-ancestor '@{u}' HEAD; then
    # Refuse conflicting merges without leaving unresolved files in the vault.
    git merge-tree --write-tree HEAD '@{u}' >/dev/null
    git merge -q --no-edit --no-overwrite-ignore '@{u}'
fi
phase push
if test "$(git rev-parse HEAD)" != "$(git rev-parse '@{u}')"; then
    git push -q origin "refs/heads/$branch:refs/heads/$branch"
fi
phase ok
