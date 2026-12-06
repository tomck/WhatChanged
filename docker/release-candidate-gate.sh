#!/usr/bin/env bash
# Run every required unsigned release-candidate gate in a fixed order and leave
# an audit record even when a leg fails or the run is interrupted.
set -euo pipefail

root_dir=$(cd "$(dirname "$0")/.." && pwd)
output_root=${WHAT_CHANGED_GATE_OUTPUT_ROOT:-$root_dir/dist/release-gates}

gate_names=(
  php-psr12-style
  python-readability
  shell-readability
  apache-freepbx-17
  nginx-freepbx-17
  legacy-php-compatibility
  freepbx-16-15-14-real-images
)
gate_scripts=(
  docker/php-style-gate.sh
  docker/python-style-gate.sh
  docker/shell-style-gate.sh
  docker/lab-gate.sh
  docker/nginx-lab-gate.sh
  docker/legacy-compatibility-gate.sh
  docker/legacy-real-image-gate.sh
)

usage() {
  cat <<'EOF'
Usage: ./docker/release-candidate-gate.sh [--list|--check-plan]

Without an option, runs every required unsigned release-candidate gate and
writes logs plus a durable summary beneath dist/release-gates/.

  --list        Print the ordered gate name and repository-relative command.
  --check-plan  Fail unless the complete fixed gate plan is executable.
EOF
}

list_plan() {
  local index
  for index in "${!gate_names[@]}"; do
    printf '%s\t./%s\n' "${gate_names[$index]}" "${gate_scripts[$index]}"
  done
}

check_plan() {
  local expected_names expected_scripts index script
  expected_names='php-psr12-style python-readability shell-readability apache-freepbx-17 nginx-freepbx-17 legacy-php-compatibility freepbx-16-15-14-real-images'
  expected_scripts='docker/php-style-gate.sh docker/python-style-gate.sh docker/shell-style-gate.sh docker/lab-gate.sh docker/nginx-lab-gate.sh docker/legacy-compatibility-gate.sh docker/legacy-real-image-gate.sh'

  if [[ "${gate_names[*]}" != "$expected_names" || "${gate_scripts[*]}" != "$expected_scripts" ]]; then
    echo 'The release-candidate gate plan is incomplete or out of order.' >&2
    return 1
  fi

  for index in "${!gate_scripts[@]}"; do
    script=$root_dir/${gate_scripts[$index]}
    if [[ ! -f "$script" || ! -x "$script" ]]; then
      printf 'Required release gate is missing or not executable: %s\n' "$script" >&2
      return 1
    fi
  done
}

case ${1:-} in
  --list)
    [[ $# -eq 1 ]] || { usage >&2; exit 2; }
    list_plan
    exit 0
    ;;
  --check-plan)
    [[ $# -eq 1 ]] || { usage >&2; exit 2; }
    check_plan
    echo 'Release-candidate gate plan is complete and executable'
    exit 0
    ;;
  -h|--help)
    usage
    exit 0
    ;;
  '')
    ;;
  *)
    usage >&2
    exit 2
    ;;
esac

check_plan

utc_now() {
  date -u '+%Y-%m-%dT%H:%M:%SZ'
}

sha256_file() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  else
    shasum -a 256 "$1" | awk '{print $1}'
  fi
}

source_fingerprint() {
  python3 - "$root_dir" <<'PY'
import hashlib
import os
import subprocess
import sys

root = os.path.realpath(sys.argv[1])
listed = subprocess.check_output(
    ["git", "-C", root, "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
)
paths = sorted(set(path for path in listed.split(b"\0") if path))
digest = hashlib.sha256()
for encoded in paths:
    relative = encoded.decode("utf-8", "surrogateescape")
    absolute = os.path.join(root, relative)
    digest.update(b"path\0" + encoded + b"\0")
    if os.path.islink(absolute):
        target = os.readlink(absolute).encode("utf-8", "surrogateescape")
        digest.update(b"symlink\0" + target + b"\0")
        continue
    if not os.path.isfile(absolute):
        digest.update(b"non-file\0")
        continue
    digest.update(b"file\0")
    with open(absolute, "rb") as source:
        while True:
            chunk = source.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    digest.update(b"\0")
print(digest.hexdigest())
PY
}

run_stamp=$(date -u '+%Y%m%dT%H%M%SZ')
run_dir=$output_root/$run_stamp
if [[ -e "$run_dir" ]]; then
  printf 'Refusing to overwrite an existing release-gate record: %s\n' "$run_dir" >&2
  exit 1
fi
mkdir -p "$run_dir/logs"

started_at=$(utc_now)
commit=$(git -C "$root_dir" rev-parse HEAD)
branch=$(git -C "$root_dir" symbolic-ref --quiet --short HEAD || printf '(detached)')
if [[ -n $(git -C "$root_dir" status --porcelain=v1 --untracked-files=normal) ]]; then
  worktree_state=dirty
else
  worktree_state=clean
fi
source_sha256=$(source_fingerprint)

cat >"$run_dir/metadata.tsv" <<EOF
field	value
format	what-changed-release-candidate-gate-v1
started_at_utc	$started_at
commit	$commit
branch	$branch
worktree	$worktree_state
source_sha256	$source_sha256
EOF
printf 'gate\tcommand\tstarted_at_utc\tfinished_at_utc\tduration_seconds\tstatus\texit_code\tlog_sha256\n' \
  >"$run_dir/results.tsv"
printf 'status\trunning\ncurrent_gate\tnot_started\n' >"$run_dir/state.tsv"

render_summary() {
  local final_status current_gate finished_at
  final_status=$(awk -F '\t' '$1 == "status" {print $2}' "$run_dir/state.tsv")
  current_gate=$(awk -F '\t' '$1 == "current_gate" {print $2}' "$run_dir/state.tsv")
  finished_at=$(awk -F '\t' '$1 == "finished_at_utc" {print $2}' "$run_dir/state.tsv")
  {
    printf '# WhatChanged release-candidate gate\n\n'
    printf -- '- Status: **%s**\n' "$final_status"
    printf -- '- Started (UTC): `%s`\n' "$started_at"
    if [[ -n "$finished_at" ]]; then
      printf -- '- Finished (UTC): `%s`\n' "$finished_at"
    fi
    printf -- '- Current/last gate: `%s`\n' "$current_gate"
    printf -- '- Commit: `%s`\n' "$commit"
    printf -- '- Branch: `%s`\n' "$branch"
    printf -- '- Worktree: `%s`\n' "$worktree_state"
    printf -- '- Source fingerprint (SHA-256): `%s`\n\n' "$source_sha256"
    printf '## Gate results\n\n'
    printf '| Gate | Command | Duration | Status | Exit | Log SHA-256 |\n'
    printf '| --- | --- | ---: | --- | ---: | --- |\n'
    tail -n +2 "$run_dir/results.tsv" | while IFS=$'\t' read -r gate command _started _finished duration status code log_sha; do
      printf '| %s | `%s` | %ss | %s | %s | `%s` |\n' \
        "$gate" "$command" "$duration" "$status" "$code" "$log_sha"
    done
    if [[ -s "$run_dir/artifacts.tsv" ]]; then
      printf '\n## Final unsigned artifacts\n\n'
      printf '| File | Bytes | SHA-256 |\n'
      printf '| --- | ---: | --- |\n'
      tail -n +2 "$run_dir/artifacts.tsv" | while IFS=$'\t' read -r file bytes sha; do
        printf '| `%s` | %s | `%s` |\n' "$file" "$bytes" "$sha"
      done
    fi
    printf '\nThis record covers the unsigned candidate gates only. The exact returned signed module archive must still pass Module Admin validation before publication.\n'
  } >"$run_dir/summary.md.tmp"
  mv "$run_dir/summary.md.tmp" "$run_dir/summary.md"
}

finish_unexpected() {
  local code=$?
  if [[ $code -ne 0 ]]; then
    printf 'status\tfailed_or_interrupted\ncurrent_gate\t%s\nfinished_at_utc\t%s\n' \
      "${current_gate:-unknown}" "$(utc_now)" >"$run_dir/state.tsv"
    render_summary
    printf 'Release-candidate gate did not complete. Evidence: %s\n' "$run_dir/summary.md" >&2
  fi
}
trap finish_unexpected EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

for index in "${!gate_names[@]}"; do
  current_gate=${gate_names[$index]}
  relative_script=${gate_scripts[$index]}
  command=./$relative_script
  log=$run_dir/logs/$current_gate.log
  leg_started_at=$(utc_now)
  leg_started_epoch=$(date +%s)
  printf 'status\trunning\ncurrent_gate\t%s\n' "$current_gate" >"$run_dir/state.tsv"
  render_summary
  printf '\n=== %s: %s ===\n' "$current_gate" "$command"

  set +e
  (cd "$root_dir" && "$root_dir/$relative_script") 2>&1 | tee "$log"
  code=${PIPESTATUS[0]}
  set -e

  leg_finished_at=$(utc_now)
  duration=$(( $(date +%s) - leg_started_epoch ))
  log_sha256=$(sha256_file "$log")
  if [[ $code -eq 0 ]]; then
    leg_status=passed
  else
    leg_status=failed
  fi
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
    "$current_gate" "$command" "$leg_started_at" "$leg_finished_at" \
    "$duration" "$leg_status" "$code" "$log_sha256" >>"$run_dir/results.tsv"
  render_summary
  if [[ $code -ne 0 ]]; then
    exit "$code"
  fi
done

source "$root_dir/deploy/release-versions.sh"
artifacts=(
  "dist/pendingchanges-$module_version.tgz"
  "dist/what-changed-watcher_${watcher_version}_all.deb"
  "dist/what-changed-watcher-portable_$watcher_version.tar.gz"
)
printf 'file\tbytes\tsha256\n' >"$run_dir/artifacts.tsv"
for artifact in "${artifacts[@]}"; do
  if [[ ! -f "$root_dir/$artifact" ]]; then
    printf 'Required final artifact is missing after the gates: %s\n' "$artifact" >&2
    exit 1
  fi
  bytes=$(wc -c <"$root_dir/$artifact" | tr -d ' ')
  printf '%s\t%s\t%s\n' "$artifact" "$bytes" "$(sha256_file "$root_dir/$artifact")" \
    >>"$run_dir/artifacts.tsv"
done

printf 'status\tpassed\ncurrent_gate\tcomplete\nfinished_at_utc\t%s\n' "$(utc_now)" >"$run_dir/state.tsv"
render_summary
trap - EXIT INT TERM
printf '\nAll WhatChanged unsigned release-candidate gates passed.\nEvidence: %s\n' "$run_dir/summary.md"
