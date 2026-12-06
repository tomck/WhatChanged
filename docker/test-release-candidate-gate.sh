#!/usr/bin/env bash
set -euo pipefail

root_dir=$(cd "$(dirname "$0")/.." && pwd)
gate=$root_dir/docker/release-candidate-gate.sh

expected=$(printf '%s\n' \
  $'php-psr12-style\t./docker/php-style-gate.sh' \
  $'python-readability\t./docker/python-style-gate.sh' \
  $'shell-readability\t./docker/shell-style-gate.sh' \
  $'apache-freepbx-17\t./docker/lab-gate.sh' \
  $'nginx-freepbx-17\t./docker/nginx-lab-gate.sh' \
  $'legacy-php-compatibility\t./docker/legacy-compatibility-gate.sh' \
  $'freepbx-16-15-14-real-images\t./docker/legacy-real-image-gate.sh')
actual=$($gate --list)

if [[ "$actual" != "$expected" ]]; then
  printf 'Release gate plan changed unexpectedly.\nExpected:\n%s\nActual:\n%s\n' \
    "$expected" "$actual" >&2
  exit 1
fi

$gate --check-plan >/dev/null

for required in metadata.tsv results.tsv state.tsv summary.md artifacts.tsv; do
  grep -q "$required" "$gate" || {
    printf 'Release gate no longer records required evidence: %s\n' "$required" >&2
    exit 1
  }
done

fixture=$(mktemp -d)
trap 'rm -rf "$fixture"' EXIT
mkdir -p "$fixture/docker" "$fixture/deploy" "$fixture/dist"
cp "$gate" "$fixture/docker/release-candidate-gate.sh"
chmod 0755 "$fixture/docker/release-candidate-gate.sh"
for script in php-style-gate.sh python-style-gate.sh shell-style-gate.sh lab-gate.sh nginx-lab-gate.sh legacy-compatibility-gate.sh legacy-real-image-gate.sh; do
  printf '#!/usr/bin/env bash\nset -euo pipefail\necho "fixture %s passed"\n' "$script" \
    >"$fixture/docker/$script"
  chmod 0755 "$fixture/docker/$script"
done
printf 'module_version=17.0.0.0\nwatcher_version=0.0.0\n' >"$fixture/deploy/release-versions.sh"
printf 'module fixture\n' >"$fixture/dist/pendingchanges-17.0.0.0.tgz"
printf 'deb fixture\n' >"$fixture/dist/what-changed-watcher_0.0.0_all.deb"
printf 'portable fixture\n' >"$fixture/dist/what-changed-watcher-portable_0.0.0.tar.gz"
git -C "$fixture" init -q
git -C "$fixture" add docker deploy
git -C "$fixture" -c user.name=Fixture -c user.email=fixture.invalid commit -q -m fixture

WHAT_CHANGED_GATE_OUTPUT_ROOT="$fixture/pass-records" \
  "$fixture/docker/release-candidate-gate.sh" >/dev/null
pass_summary=$(find "$fixture/pass-records" -mindepth 2 -maxdepth 2 -name summary.md -print)
pass_results=$(dirname "$pass_summary")/results.tsv
pass_artifacts=$(dirname "$pass_summary")/artifacts.tsv
grep -q 'Status: \*\*passed\*\*' "$pass_summary"
[[ $(tail -n +2 "$pass_results" | wc -l | tr -d ' ') == 7 ]]
[[ $(tail -n +2 "$pass_artifacts" | wc -l | tr -d ' ') == 3 ]]

printf '#!/usr/bin/env bash\nexit 7\n' >"$fixture/docker/nginx-lab-gate.sh"
chmod 0755 "$fixture/docker/nginx-lab-gate.sh"
set +e
WHAT_CHANGED_GATE_OUTPUT_ROOT="$fixture/fail-records" \
  "$fixture/docker/release-candidate-gate.sh" >/dev/null 2>&1
failure_code=$?
set -e
[[ $failure_code == 7 ]]
fail_summary=$(find "$fixture/fail-records" -mindepth 2 -maxdepth 2 -name summary.md -print)
grep -q 'Status: \*\*failed_or_interrupted\*\*' "$fail_summary"
grep -q $'nginx-freepbx-17\t./docker/nginx-lab-gate.sh' "$(dirname "$fail_summary")/results.tsv"

echo 'Release-candidate gate plan regression passed'
