#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$root/upstream.lock"
review_ice="${REVIEW_ICE:-0}"
[[ "$review_ice" == 0 || "$review_ice" == 1 ]] || exit 2
if [[ -e "$root/audit-src/.git" || -e "$root/evidence/result.txt" ]]; then
  echo 'Use a fresh audit workspace; existing evidence is not overwritten.' >&2
  exit 2
fi
mkdir -p "$root/evidence" "$root/audit-src"
e="$root/evidence"
cd "$root/audit-src"
git init -q
git config user.name 'Fusion audit'
git config user.email 'fusion-audit@users.noreply.github.com'
# Each remote gets its own shallow boundary file. The audit repository
# borrows immutable objects and never fetches from multiple remotes itself.
mkdir -p "$root/audit-objects"
fetch() {
  local attempt slot="$root/audit-objects/$3"
  mkdir -p "$slot"
  git -C "$slot" init -q --bare
  for attempt in 1 2 3; do
    if git -C "$slot" fetch --no-tags --depth=1 "$1" "$2"; then break; fi
    if [[ "$attempt" == 3 ]]; then return 1; fi
    sleep "$((attempt * 5))"
  done
  test "$(git -C "$slot" rev-parse FETCH_HEAD)" = "$2"
  printf '%s\n' "$slot/objects" >> .git/objects/info/alternates
  git update-ref "refs/audit/$3" "$2"
}

fetch "$CANDIDATE_REPO" "$CANDIDATE" candidate
fetch "$ACK_REPO" "$ACK_OLD" ack-old
fetch "$ACK_REPO" "$ACK_NEW" ack-new
fetch "$OEM_REPO" "$OEM_BASE" oem-base
fetch "$OEM_REPO" "$OEM_NEW" oem-new
git checkout --detach refs/audit/candidate
git diff --stat refs/audit/oem-base refs/audit/oem-new > "$e/oem-update.stat"
git diff --name-status refs/audit/oem-base refs/audit/oem-new > "$e/oem-update.files"
git diff --stat refs/audit/ack-old refs/audit/candidate > "$e/candidate-vs-ack.stat"
git diff --name-status refs/audit/ack-old refs/audit/candidate > "$e/candidate-vs-ack.files"
git diff --stat refs/audit/ack-old refs/audit/ack-new > "$e/ack-update.stat"
git diff --name-status refs/audit/ack-old refs/audit/ack-new > "$e/ack-update.files"
git diff --binary --full-index refs/audit/ack-old refs/audit/ack-new > "$root/ack-update.patch"
# Trial only: no commit, no push, no automatic conflict resolution.
set +e
git apply --3way --index "$root/ack-update.patch" > "$e/ack-apply.log" 2>&1
rc=$?
set -e
git status --short > "$e/trial-status.txt"
git diff --name-only --diff-filter=U > "$e/conflicts.txt"
git ls-files -u > "$e/unmerged-index.txt"
printf 'apply_exit=%s
conflict_files=%s
' "$rc" "$(wc -l < "$e/conflicts.txt")" | tee "$e/result.txt"
cp "$root/upstream.lock" "$e/"
if (( rc != 0 )); then
  [[ "$review_ice" == 1 ]] || exit 1
  # Explicit opt-in; original failing evidence remains intact.
  python3 "$root/scripts/resolve-ice-audit.py" | tee "$e/ice-resolution.log"
  git diff --name-only --diff-filter=U > "$e/post-resolution-conflicts.txt"
  test ! -s "$e/post-resolution-conflicts.txt"
  git diff --cached --stat > "$e/post-resolution.stat"
  printf 'reviewed_ice_trial=1\n' >> "$e/result.txt"
fi
git diff --cached --check > "$e/diff-check.txt"
printf 'Trial applied; not committed, not compiled, not boot-verified.
' >> "$e/result.txt"
