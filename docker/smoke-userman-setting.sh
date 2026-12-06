#!/bin/sh
# Exercise User Management profile and UCP forms against the disposable Docker lab.
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
export PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin"
BASE_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:8080}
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
  compose exec -T custom-watcher python -c 'import json;s=json.load(open("/var/lib/pendingchanges-watcher/status.json"));print("pending="+str(s.get("need_reload"))+" provenance="+str(s.get("baseline_provenance",{}).get("state"))+" tables="+str(len(s.get("database_drift",{})))+" astdb="+str(len(s.get("astdb_drift",[])))+" files="+str(len(s.get("file_drift",[]))))'
  echo 'Timed out waiting for a fresh User Management watcher observation.' >&2
  return 1
}

status_clean='not s["need_reload"] and not s["database_drift"] and not s["astdb_drift"] and not s["file_drift"] and not s.get("voicemail_drift") and s.get("baseline_provenance",{}).get("state")=="trusted"'
wait_clean() { wait_for "$status_clean"; }

observed_at() {
  compose exec -T custom-watcher python -c 'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["observed_at"])'
}

wait_newer() {
  previous=$1
  wait_for "s['observed_at'] > $previous"
}

apply_clean() {
  before=$(observed_at)
  "$ROOT_DIR/docker/apply-freepbx.sh" >/dev/null
  wait_for "s['observed_at'] > $before and $status_clean"
}

apply_if_pending() {
  pending=$(compose exec -T custom-watcher python -c 'import json;print(int(json.load(open("/var/lib/pendingchanges-watcher/status.json")).get("need_reload",False)))')
  if [ "$pending" = 1 ]; then
    apply_clean
  else
    wait_for "s.get('baseline_provenance',{}).get('state')=='trusted' and __import__('time').time()-s.get('observed_at',0)<120"
    echo 'No Apply Config request was pending for this User Management form change.'
  fi
}

run_helper() {
  action=$1
  compose exec -T -e FREEPBX_USERMAN_ACTION="$action" pbx \
    sh -lc 'su -s /bin/sh asterisk -c "php /srv/pendingchanges/docker/seed-userman-setting.php"'
}

fixture_id() {
  run_helper id
}

run_form() {
  action=$1
  user_id=$(fixture_id)
  FREEPBX_USERMAN_FORM_ACTION="$action" FREEPBX_LAB_USER_ID="$user_id" \
    FREEPBX_LAB_URL="$BASE_URL" python3 "$ROOT_DIR/docker/userman-form-fixture.py"
}

begin_case() {
  case_name="userman-$1-$(date +%s)"
  "$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null
}

assert_report() {
  case_name=$1
  expected=$2
  report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name")
  printf '%s' "$report" | python3 -c '
import json,sys
r=json.load(sys.stdin)
changes=r["changes"]
expected=set(sys.argv[1].split(","))
assert expected.issubset({c.get("name") for c in changes if c.get("source")=="database"})
encoded=json.dumps(r,sort_keys=True)
for value in ("whatchanged_alpha_fixture","alpha@example.invalid","alpha-updated@example.invalid","WhatChanged Alpha Fixture","Synthetic Alpha User","7998","7999"):
    assert value not in encoded
for item in changes:
    assert "columns" in item or item.get("source") != "database"
print("discovery sources="+",".join(sorted({c["source"] for c in changes}))+" tables="+",".join(sorted({c["name"] for c in changes if c.get("source")=="database"}))+" apply_config_pending="+str(r["apply_config_pending"]).lower())
' "$expected"
}

cleanup_owned() {
  before=$(observed_at)
  run_helper cleanup >/dev/null
  FREEPBX_USERMAN_FORM_ACTION=cleanup-extensions FREEPBX_LAB_URL="$BASE_URL" \
    python3 "$ROOT_DIR/docker/userman-form-fixture.py" >/dev/null
  wait_newer "$before"
  apply_clean
}

finish() {
  result=$?
  trap - EXIT HUP INT TERM
  if [ "$result" -ne 0 ]; then
    if ! cleanup_owned; then
      echo 'Could not restore owned User Management fixtures automatically; inspect only the disposable Docker lab before rerunning.' >&2
    fi
  fi
  exit "$result"
}
trap finish EXIT HUP INT TERM

# Require a recent, trusted clean observation before preparing any fixture.
wait_for "($status_clean) and s.get('observed_at',0)>0 and __import__('time').time()-s['observed_at']<120"
before=$(observed_at)
run_helper create >/dev/null
wait_newer "$before"
apply_clean
run_form inspect >/dev/null

# The Userman fixture is already present from the reviewed handoff and ownership
# is verified by both the BMO helper and the authenticated edit form.
before=$(observed_at)
FREEPBX_USERMAN_FORM_ACTION=create-extensions FREEPBX_LAB_URL="$BASE_URL" \
  python3 "$ROOT_DIR/docker/userman-form-fixture.py"
wait_newer "$before"
apply_clean
run_form inspect >/dev/null

# Profile fields share the bounded userman_users persistence group.
begin_case profile
before=$(observed_at)
run_form profile
run_form verify-profile
wait_newer "$before"
wait_for "any(u.get('identity',{}).get('username')=='whatchanged_alpha_fixture' and {'email','timezone','fname','lname','displayname'}.issubset(set(u.get('fields',{}))) for u in s['database_drift'].get('userman_users',{}).get('updated',[]))"
assert_report "$case_name" userman_users
apply_if_pending

# UCP Miscellaneous/Settings assignment: one extension, then two extensions.
begin_case ucp-one
before=$(observed_at)
run_form ucp-one
run_form verify-ucp-one
wait_newer "$before"
wait_for "any(r.get('username')=='whatchanged_alpha_fixture' and r.get('module')=='ucp|Settings' and r.get('key')=='assigned' for group in ('added','updated') for r in s['database_drift'].get('userman_users_settings',{}).get(group,[]))"
assert_report "$case_name" userman_users_settings
apply_if_pending

begin_case ucp-multiple
before=$(observed_at)
run_form ucp-multiple
run_form verify-ucp-multiple
wait_newer "$before"
wait_for "any(u.get('username',u.get('identity',{}).get('username'))=='whatchanged_alpha_fixture' and u.get('module',u.get('identity',{}).get('module'))=='ucp|Settings' and u.get('key',u.get('identity',{}).get('key'))=='assigned' and (group=='added' or {'val'}.issubset(set(u.get('fields',{})))) for group in ('updated','added') for u in s['database_drift'].get('userman_users_settings',{}).get(group,[]))"
assert_report "$case_name" userman_users_settings
apply_if_pending

# UCP login permission is a distinct user-facing setting, not account disablement.
begin_case ucp-login
before=$(observed_at)
run_form ucp-login-disabled
run_form verify-ucp-login-disabled
wait_newer "$before"
wait_for "any(u.get('username',u.get('identity',{}).get('username'))=='whatchanged_alpha_fixture' and u.get('module',u.get('identity',{}).get('module'))=='ucp|Global' and u.get('key',u.get('identity',{}).get('key'))=='allowLogin' for group in ('updated','added') for u in s['database_drift'].get('userman_users_settings',{}).get(group,[]))"
assert_report "$case_name" userman_users_settings
apply_if_pending

begin_case ucp-login
before=$(observed_at)
run_form ucp-login-enabled
run_form verify-ucp-login-enabled
wait_newer "$before"
wait_for "any(u.get('username',u.get('identity',{}).get('username'))=='whatchanged_alpha_fixture' and u.get('module',u.get('identity',{}).get('module'))=='ucp|Global' and u.get('key',u.get('identity',{}).get('key'))=='allowLogin' for group in ('updated','added') for u in s['database_drift'].get('userman_users_settings',{}).get(group,[]))"
assert_report "$case_name" userman_users_settings
apply_if_pending

cleanup_owned
compose exec -T pbx php -r 'require "/etc/freepbx.conf"; $u=FreePBX::Userman()->getUserByUsername("whatchanged_alpha_fixture"); if (!empty($u["id"])) { exit(1); } $users=FreePBX::Core()->listUsers(); foreach (["7998","7999"] as $id) { if (isset($users[$id])) { exit(2); } }'
wait_clean
echo 'Authenticated User Management profile and UCP form lifecycle passed with a trusted clean finish.'
