#!/bin/sh
# Exercise Core call-recording policies on the disposable Docker extension only.
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
BASE_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:8080}
export PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin"
case "$BASE_URL" in http://127.0.0.1:*|http://localhost:*) ;; *) echo 'Refusing non-local FreePBX URL.' >&2; exit 2 ;; esac
compose() { docker compose -f "$COMPOSE_FILE" "$@"; }

wait_for() {
  expression=$1
  attempts=0
  while [ "$attempts" -lt 90 ]; do
    if compose exec -T custom-watcher python -c "import json;s=json.load(open('/var/lib/pendingchanges-watcher/status.json'));assert $expression" >/dev/null 2>&1; then
      return 0
    fi
    attempts=$((attempts + 1))
    sleep 1
  done
  compose exec -T custom-watcher python -c 'import json;s=json.load(open("/var/lib/pendingchanges-watcher/status.json"));print("pending="+str(s.get("need_reload"))+" provenance="+str(s.get("baseline_provenance",{}).get("state"))+" tables="+str(len(s.get("database_drift",{})))+" astdb_groups="+str(len(s.get("astdb_drift",{})))+" files="+str(len(s.get("file_drift",{}))))'
  echo 'Timed out waiting for a fresh call-recording watcher observation.' >&2
  return 1
}

clean_state='not s["need_reload"] and not any(v.get("added") or v.get("removed") or v.get("updated") for v in s["database_drift"].values()) and not s["astdb_drift"] and not s["file_drift"] and not s.get("voicemail_drift") and s.get("baseline_provenance",{}).get("state")=="trusted"'
wait_clean() { wait_for "$clean_state"; }
observed_at() { compose exec -T custom-watcher python -c 'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["observed_at"])'; }
wait_newer() { previous=$1; wait_for "s.get('observed_at',0)>$previous"; }

apply_clean() {
  before=$(observed_at)
  "$ROOT_DIR/docker/apply-freepbx.sh" >/dev/null
  wait_for "s.get('observed_at',0)>$before and $clean_state"
}

fixture() {
  action=$1
  FREEPBX_LAB_URL="$BASE_URL" FREEPBX_VOICEMAIL_ACTION="$action" \
    python3 "$ROOT_DIR/docker/seed-voicemail-fixture.py"
}

cleanup_owned() {
  before=$(observed_at)
  fixture cleanup >/dev/null
  wait_newer "$before"
  pending=$(compose exec -T custom-watcher python -c 'import json;print(int(json.load(open("/var/lib/pendingchanges-watcher/status.json")).get("need_reload",False)))')
  if [ "$pending" = 1 ]; then apply_clean; else wait_clean; fi
}

finish() {
  result=$?
  trap - EXIT HUP INT TERM
  if [ "$result" -ne 0 ]; then
    if ! cleanup_owned; then
      echo 'Could not remove the owned synthetic Core extension automatically; inspect only the disposable Docker lab.' >&2
    fi
  fi
  exit "$result"
}
trap finish EXIT HUP INT TERM

assert_recording_observation() {
  control=$1
  compose exec -T custom-watcher python - "$control" <<'PY'
import json
import sys
import time

control = sys.argv[1]
suffixes = {
    'recording_in_external': 'recording/in/external',
    'recording_out_external': 'recording/out/external',
    'recording_in_internal': 'recording/in/internal',
    'recording_out_internal': 'recording/out/internal',
    'recording_ondemand': 'recording/ondemand',
    'recording_priority': 'recording/priority',
}
assert control in suffixes
status_path = '/var/lib/pendingchanges-watcher/status.json'
expected = '/AMPUSER/79021/' + suffixes[control]
for _ in range(90):
    status = json.load(open(status_path))
    astdb = status.get('astdb_drift', {})
    rows = [row for kind in ('added', 'removed', 'updated') for row in astdb.get(kind, [])]
    if any(row.get('key') == expected for row in rows):
        break
    time.sleep(1)
else:
    raise RuntimeError('watcher did not observe the expected recording setting within 90 seconds')
assert status.get('baseline_provenance', {}).get('state') == 'trusted'
database = status.get('database_drift', {})
for table, groups in database.items():
    for kind in ('added', 'removed', 'updated'):
        for row in groups.get(kind, []):
            identity = row.get('identity', row)
            assert table == 'sip' and str(identity.get('id', '')) == '79021'
            assert identity.get('keyword') == control
astdb = status.get('astdb_drift', {})
rows = [row for group in astdb.values() if isinstance(group, list) for row in group]
keys = [str(row.get('key', '')) for row in rows]
assert keys == [expected]
assert not status.get('file_drift')
print('watcher source=AMPUSER recording key observed; no unrelated table, AMPUSER key, or file changes')
PY
}

assert_discovery_report() {
  case_name=$1
  control=$2
  report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name")
  pending=$(compose exec -T custom-watcher python -c 'import json;print(int(json.load(open("/var/lib/pendingchanges-watcher/status.json")).get("need_reload",False)))')
  printf '%s' "$report" | EXPECTED_PENDING="$pending" python3 -c '
import json,os,sys
r=json.load(sys.stdin)
changes=r["changes"]
assert any(c.get("source")=="astdb" and c.get("family")=="AMPUSER" for c in changes)
encoded=json.dumps(r,sort_keys=True)
for value in ("79021","recording/in/external","recording/out/external","recording/in/internal","recording/out/internal","voicemail","callwaiting"):
    assert value not in encoded
assert r["apply_config_pending"] is (os.environ.get("EXPECTED_PENDING") == "1")
print("discovery source=AstDB family=AMPUSER apply_config_pending="+str(r["apply_config_pending"]).lower()+" values_and_record_ids=excluded")
' "$control"
}

run_case() {
  control=$1
  target=$2
  case_name="core-recording-${control}-${target}-$(date +%s)-$case_number"
  case_number=$((case_number + 1))
  "$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null
  before=$(observed_at)
  FREEPBX_LAB_URL="$BASE_URL" FREEPBX_VOICEMAIL_ACTION=change-recording \
    FREEPBX_RECORDING_CONTROL="$control" FREEPBX_RECORDING_TARGET="$target" \
    python3 "$ROOT_DIR/docker/seed-voicemail-fixture.py"
  wait_newer "$before"
  assert_recording_observation "$control"
  assert_discovery_report "$case_name" "$control"
  FREEPBX_LAB_URL="$BASE_URL" FREEPBX_VOICEMAIL_ACTION=verify-recording-presentation \
    FREEPBX_RECORDING_CONTROL="$control" FREEPBX_RECORDING_TARGET="$target" \
    python3 "$ROOT_DIR/docker/seed-voicemail-fixture.py"
  pending=$(compose exec -T custom-watcher python -c 'import json;print(int(json.load(open("/var/lib/pendingchanges-watcher/status.json")).get("need_reload",False)))')
  if [ "$pending" = 1 ]; then
    apply_clean
    set_baseline_target "$control" "$target"
  else
    wait_for "s.get('baseline_provenance',{}).get('state')=='trusted' and __import__('time').time()-s.get('observed_at',0)<120"
    echo 'No Apply Config request was pending for this recording-policy change.'
    restore=$(baseline_target "$control")
    if [ "$target" != "$restore" ]; then
      before=$(observed_at)
      FREEPBX_LAB_URL="$BASE_URL" FREEPBX_VOICEMAIL_ACTION=change-recording \
        FREEPBX_RECORDING_CONTROL="$control" FREEPBX_RECORDING_TARGET="$restore" \
        python3 "$ROOT_DIR/docker/seed-voicemail-fixture.py" >/dev/null
      wait_newer "$before"
      restore_pending=$(compose exec -T custom-watcher python -c 'import json;print(int(json.load(open("/var/lib/pendingchanges-watcher/status.json")).get("need_reload",False)))')
      if [ "$restore_pending" = 1 ]; then
        apply_clean
        set_baseline_target "$control" "$restore"
      else
        wait_clean
      fi
      echo 'Restored the synthetic setting to its pre-case value without Apply Config.'
    fi
  fi
}

has_control() { printf '%s\n' "$control_listing" | sed -n "s/^\($1\) —.*/\1/p" | grep -qx "$1"; }
baseline_target() { eval "printf '%s' \"\$baseline_$1\""; }
set_baseline_target() { eval "baseline_$1=\$2"; }

wait_for "($clean_state) and s.get('observed_at',0)>0 and __import__('time').time()-s['observed_at']<120"
case_number=1
# These dynamically named values are read and updated through baseline_target
# and set_baseline_target so one control loop can preserve each original value.
# shellcheck disable=SC2034
baseline_recording_in_external=dontcare
# shellcheck disable=SC2034
baseline_recording_out_external=dontcare
# shellcheck disable=SC2034
baseline_recording_in_internal=dontcare
# shellcheck disable=SC2034
baseline_recording_out_internal=dontcare
# shellcheck disable=SC2034
baseline_recording_ondemand=disable
# shellcheck disable=SC2034
baseline_recording_priority=priority-home
before=$(observed_at)
fixture create-recording
wait_newer "$before"
apply_clean

control_listing=$(fixture inspect-recording)
printf '%s\n' "$control_listing"

for control in recording_in_external recording_out_external recording_in_internal recording_out_internal; do
  if ! has_control "$control"; then
    echo "Recording control unavailable on this form: $control"
    continue
  fi
  if [ "$control" = recording_in_external ]; then
    for target in force yes dontcare no never dontcare; do run_case "$control" "$target"; done
  else
    for target in force never dontcare; do run_case "$control" "$target"; done
  fi
done

if has_control recording_ondemand; then
  for target in enable override disable; do run_case recording_ondemand "$target"; done
else
  echo 'On-demand recording control unavailable on this form.'
fi

if has_control recording_priority; then
  run_case recording_priority priority-up
  run_case recording_priority priority-home
else
  echo 'Recording priority control unavailable on this form.'
fi

cleanup_owned
wait_clean
echo 'Authenticated Core call-recording lifecycle passed with no call or audio activity and a trusted-clean finish.'
