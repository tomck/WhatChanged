#!/bin/sh
# Exercise mailbox email through the authenticated FreePBX form in Docker only.
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
export PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin"
compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
fixture() { FREEPBX_VOICEMAIL_ACTION="$1" python3 "$ROOT_DIR/docker/seed-voicemail-fixture.py"; }

wait_for() {
  expression=$1
  attempts=0
  while [ "$attempts" -lt 60 ]; do
    if compose exec -T custom-watcher python -c "$expression" >/dev/null 2>&1; then
      return 0
    fi
    attempts=$((attempts + 1))
    sleep 1
  done
  compose exec -T custom-watcher python -c 'import json; s=json.load(open("/var/lib/pendingchanges-watcher/status.json")); print("pending="+str(s.get("need_reload"))+" provenance="+str(s.get("baseline_provenance",{}).get("state"))+" voicemail_changes="+str(len(s.get("voicemail_drift",[]))))'
  echo 'Timed out waiting for the voicemail watcher condition.' >&2
  return 1
}

wait_clean() {
  wait_for 'import json; s=json.load(open("/var/lib/pendingchanges-watcher/status.json")); assert not s["need_reload"] and not s["database_drift"] and not s["astdb_drift"] and not s["file_drift"] and not s.get("voicemail_drift") and s.get("baseline_provenance",{}).get("state")=="trusted"'
}

apply_clean() {
  before=$(compose exec -T custom-watcher python -c 'import json; print(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["observed_at"])')
  "$ROOT_DIR/docker/apply-freepbx.sh" >/dev/null
  wait_for "import json; s=json.load(open('/var/lib/pendingchanges-watcher/status.json')); assert s['observed_at'] > $before and not s['need_reload'] and not s['database_drift'] and not s['astdb_drift'] and not s['file_drift'] and not s.get('voicemail_drift') and s.get('baseline_provenance',{}).get('state') == 'trusted'"
}

cleanup_owned() {
  before=$(compose exec -T custom-watcher python -c 'import json; print(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["observed_at"])')
  fixture cleanup >/dev/null
  wait_for "import json; s=json.load(open('/var/lib/pendingchanges-watcher/status.json')); assert s['observed_at'] > $before"
  pending=$(compose exec -T custom-watcher python -c 'import json; print(int(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["need_reload"]))')
  if [ "$pending" = 1 ]; then
    apply_clean
  else
    wait_for "import json; s=json.load(open('/var/lib/pendingchanges-watcher/status.json')); assert s['observed_at'] > $before and not s['need_reload'] and not s['database_drift'] and not s['astdb_drift'] and not s['file_drift'] and not s.get('voicemail_drift') and s.get('baseline_provenance',{}).get('state') == 'trusted'"
  fi
}

finish() {
  result=$?
  trap - EXIT HUP INT TERM
  if [ "$result" -ne 0 ]; then
    if ! cleanup_owned; then
      echo 'Could not restore the owned voicemail fixture automatically; inspect only the disposable lab before rerunning.' >&2
    fi
  fi
  exit "$result"
}
trap finish EXIT HUP INT TERM

cleanup_owned
fixture create
wait_for 'import json; s=json.load(open("/var/lib/pendingchanges-watcher/status.json")); assert s["need_reload"]'
apply_clean
wait_clean

case_name="voicemail-email-$(date +%s)"
"$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null
fixture change-email
wait_for 'import json; s=json.load(open("/var/lib/pendingchanges-watcher/status.json")); changes=[c for c in s.get("voicemail_drift",[]) if c.get("context")=="default" and c.get("mailbox")=="79021" and c.get("change")=="updated"]; fields=changes[0].get("fields",{}) if len(changes)==1 else {}; assert fields.get("email")=={"before":"voicemail-before@example.invalid","after":"voicemail-after@example.invalid"} and fields.get("password")=={"before":"protected value changed","after":"protected value changed"} and set(fields)=={"email","password"}'

report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name")
printf '%s' "$report" | python3 -c 'import json,sys; r=json.load(sys.stdin); assert any(c.get("source")=="file" and c.get("path")=="generated/voicemail.conf" for c in r["changes"]); assert "apply_config_pending" in r and "setting_appeared_immediately_effective" in r; assert "voicemail-before@example.invalid" not in json.dumps(r) and "voicemail-after@example.invalid" not in json.dumps(r)'

apply_clean
wait_clean
cleanup_owned
echo 'Authenticated voicemail destination-email lifecycle passed with a trusted clean finish.'
