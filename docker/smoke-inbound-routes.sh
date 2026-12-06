#!/bin/sh
# Authenticated Core inbound-route coverage on disposable extension/destination fixtures.
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
BASE_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:8080}
RUN_TAG="inbound-route-$(date +%s)"
export PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin"
case "$BASE_URL" in http://127.0.0.1:*|http://localhost:*) ;; *) echo 'Refusing non-local FreePBX URL.' >&2; exit 2 ;; esac
compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
fixture() {
  FREEPBX_LAB_URL="$BASE_URL" FREEPBX_INBOUND_ROUTE_ACTION="$1" \
    python3 "$ROOT_DIR/docker/inbound-route-fixture.py"
}

observed_at() {
  compose exec -T custom-watcher python -c 'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["observed_at"])'
}
wait_for() {
  expression=$1
  attempts=0
  while [ "$attempts" -lt 90 ]; do
    if compose exec -T custom-watcher python -c "import json,time;s=json.load(open('/var/lib/pendingchanges-watcher/status.json'));assert $expression" >/dev/null 2>&1; then
      return 0
    fi
    attempts=$((attempts + 1))
    sleep 1
  done
  compose exec -T custom-watcher python -c 'import json;s=json.load(open("/var/lib/pendingchanges-watcher/status.json"));print("pending="+str(s.get("need_reload"))+" provenance="+str(s.get("baseline_provenance",{}).get("state"))+" tables="+str(len(s.get("database_drift",{})))+" astdb_groups="+str(len(s.get("astdb_drift",{})))+" files="+str(len(s.get("file_drift",{}))))'
  echo 'Timed out waiting for a fresh inbound-route watcher observation.' >&2
  return 1
}

clean_state='not s["need_reload"] and not any(v.get("added") or v.get("removed") or v.get("updated") for v in s["database_drift"].values()) and not s["astdb_drift"] and not s["file_drift"] and not s.get("voicemail_drift") and s.get("baseline_provenance",{}).get("state")=="trusted"'
wait_clean() { wait_for "$clean_state"; }
wait_newer() { previous=$1; wait_for "s.get('observed_at',0)>$previous"; }

apply_clean() {
  before=$(observed_at)
  "$ROOT_DIR/docker/apply-freepbx.sh" >/dev/null
  wait_for "s.get('observed_at',0)>$before and $clean_state"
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
      echo 'Could not remove the owned inbound-route fixtures automatically; inspect only the disposable Docker lab.' >&2
    fi
  fi
  exit "$result"
}
trap finish EXIT HUP INT TERM

assert_report() {
  case_name=$1
  expected_columns=$2
  report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name")
  pending=$(compose exec -T custom-watcher python -c 'import json;print(int(json.load(open("/var/lib/pendingchanges-watcher/status.json")).get("need_reload",False)))')
  printf '%s' "$report" | FORBIDDEN='79041|79042|5555550142|5555550143|5555550198|WhatChanged 4D' \
      EXPECTED_PENDING="$pending" EXPECTED_COLUMNS="$expected_columns" python3 -c '
import json,os,sys
r=json.load(sys.stdin)
encoded=json.dumps(r,sort_keys=True)
assert not any(value in encoded for value in os.environ["FORBIDDEN"].split("|"))
items=[c for c in r["changes"] if c.get("source")=="database" and c.get("name")=="incoming"]
assert items, "inbound route table was absent from the discovery comparison"
columns=set()
for item in items: columns.update(item.get("columns",[]))
assert set(os.environ["EXPECTED_COLUMNS"].split(",")).issubset(columns)
assert r["apply_config_pending"] is (os.environ.get("EXPECTED_PENDING")=="1")
print("discovery source=incoming columns="+",".join(sorted(columns))+
      " apply_config_pending="+str(r["apply_config_pending"]).lower()+
      " route_values_and_identifiers=excluded")
'
}

assert_observation() {
  case_name=$1
  expected_kind=$2
  expected_fields=$3
  compose exec -T custom-watcher python - "$case_name" "$expected_kind" "$expected_fields" <<'PY'
import json
import sys
import time

case_name, expected_kind, expected_fields = sys.argv[1:]
expected_fields = set(expected_fields.split(',')) if expected_fields else set()
path = '/var/lib/pendingchanges-watcher/status.json'
for _ in range(90):
    status = json.load(open(path))
    incoming = status.get('database_drift', {}).get('incoming', {})
    rows = incoming.get(expected_kind, [])
    if rows:
        break
    time.sleep(1)
else:
    raise RuntimeError('watcher did not expose the expected inbound-route change')
assert status.get('baseline_provenance', {}).get('state') == 'trusted'
assert set(status.get('database_drift', {})) == {'incoming'}
assert not status.get('astdb_drift') and not status.get('file_drift') and not status.get('voicemail_drift')
for kind in ('added', 'removed', 'updated'):
    other = incoming.get(kind, [])
    for row in other:
        identity = row.get('identity', row)
        key = str(row.get('key', ''))
        assert str(identity.get('extension', '')) in ('5555550142', '5555550143') or '555555014' in key
        if kind == 'updated':
            changed = set(row.get('fields', {}))
        else:
            changed = set(row)
        if kind == expected_kind and row in rows:
            assert expected_fields.issubset(changed)
        else:
            # Route-key changes legitimately appear as one add and one removal.
            assert case_name.endswith('route-did') and kind in ('added', 'removed')
counts = {name: len(incoming.get(name, [])) for name in ('added', 'removed', 'updated')}
if case_name.endswith('route-did'):
    assert counts == {'added': 1, 'removed': 1, 'updated': 0}
else:
    assert counts[expected_kind] == 1
    assert sum(counts.values()) == 1
print('watcher source=incoming mutation_count='+str(sum(counts.values()))+' expected_field_names_confirmed')
PY
}

run_change() {
  case_name=$1
  case_name="$RUN_TAG-$case_name"
  action=$2
  did=$3
  cid=$4
  owner=$5
  expected_kind=$6
  expected_fields=$7
  expected_columns=$8
  expected_field=$9
  expected_after=${10}
  verify_did=${11:-$did}
  verify_cid=${12:-$cid}
  before=$(observed_at)
  "$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null
  FREEPBX_LAB_URL="$BASE_URL" FREEPBX_INBOUND_ROUTE_ACTION="$action" \
    FREEPBX_ROUTE_DID="$did" FREEPBX_ROUTE_CID="$cid" FREEPBX_ROUTE_OWNER="$owner" \
    python3 "$ROOT_DIR/docker/inbound-route-fixture.py"
  wait_newer "$before"
  assert_observation "$case_name" "$expected_kind" "$expected_fields"
  assert_report "$case_name" "$expected_columns"
  FREEPBX_LAB_URL="$BASE_URL" FREEPBX_INBOUND_ROUTE_ACTION=verify-page \
    FREEPBX_ROUTE_DID="$verify_did" FREEPBX_ROUTE_CID="$verify_cid" FREEPBX_ROUTE_OWNER="$owner" \
    FREEPBX_ROUTE_EXPECTED_FIELD="$expected_field" FREEPBX_ROUTE_EXPECTED_AFTER="$expected_after" \
    python3 "$ROOT_DIR/docker/inbound-route-fixture.py"
  pending=$(compose exec -T custom-watcher python -c 'import json;print(int(json.load(open("/var/lib/pendingchanges-watcher/status.json")).get("need_reload",False)))')
  if [ "$pending" = 1 ]; then
    apply_clean
  else
    wait_for "s.get('baseline_provenance',{}).get('state')=='trusted' and __import__('time').time()-s.get('observed_at',0)<120"
    echo "No Apply Config request was pending for case $case_name."
    echo 'This Core inbound-route handler is expected to request Apply Config; stopping after safe owner-fixture cleanup.' >&2
    return 1
  fi
  unset FREEPBX_ROUTE_DESCRIPTION FREEPBX_ROUTE_EXTENSION FREEPBX_ROUTE_PRICID FREEPBX_ROUTE_DESTINATION_CATEGORY
  unset FREEPBX_ROUTE_PRIVACYMAN FREEPBX_ROUTE_ALERTINFO_LABEL
}

wait_for "($clean_state) and s.get('observed_at',0)>0 and __import__('time').time()-s['observed_at']<120"
if compose exec -T custom-watcher python -c 'import json;s=json.load(open("/var/lib/pendingchanges-watcher/status.json"));assert s.get("baseline_provenance",{}).get("state")=="trusted"' >/dev/null 2>&1; then :; fi
fixture inventory
before=$(observed_at)
fixture prepare
wait_newer "$before"
apply_clean
fixture verify-destinations

run_change route-create-extension add-route 5555550142 '' 'WhatChanged 4D Inbound Route' added description,destination,extension,cidnum description,destination,extension,cidnum Destination 'Extension 79041'
(FREEPBX_ROUTE_DESCRIPTION='WhatChanged 4D Inbound Route Updated' run_change route-description change-route 5555550142 '' 'WhatChanged 4D Inbound Route' updated description description Description 'WhatChanged 4D Inbound Route Updated')
(FREEPBX_ROUTE_EXTENSION=5555550143 run_change route-did change-route 5555550142 '' 'WhatChanged 4D Inbound Route Updated' added extension extension 'DID number' 5555550143 5555550143 '')

before=$(observed_at)
case_name="$RUN_TAG-route-caller-id-specific"
"$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null
FREEPBX_LAB_URL="$BASE_URL" FREEPBX_INBOUND_ROUTE_ACTION=add-route \
  FREEPBX_ROUTE_DID=5555550143 FREEPBX_ROUTE_CID=5555550198 \
  FREEPBX_ROUTE_DESCRIPTION='WhatChanged 4D Caller Route' \
  FREEPBX_ROUTE_DESTINATION_CATEGORY=Extensions \
  python3 "$ROOT_DIR/docker/inbound-route-fixture.py"
wait_newer "$before"
assert_observation "$case_name" added description,destination,extension,cidnum
assert_report "$case_name" description,cidnum,destination,extension
fixture verify-distinct-routes
FREEPBX_LAB_URL="$BASE_URL" FREEPBX_INBOUND_ROUTE_ACTION=verify-page \
  FREEPBX_ROUTE_DID=5555550143 FREEPBX_ROUTE_CID=5555550198 \
  FREEPBX_ROUTE_OWNER='WhatChanged 4D Caller Route' \
  FREEPBX_ROUTE_EXPECTED_FIELD='Caller ID number' FREEPBX_ROUTE_EXPECTED_AFTER=5555550198 \
  python3 "$ROOT_DIR/docker/inbound-route-fixture.py"
pending=$(compose exec -T custom-watcher python -c 'import json;print(int(json.load(open("/var/lib/pendingchanges-watcher/status.json")).get("need_reload",False)))')
if [ "$pending" = 1 ]; then apply_clean; else echo 'Caller-ID route add did not request Apply Config.' >&2; exit 1; fi

(FREEPBX_ROUTE_PRICID=CHECKED run_change route-cid-priority change-route 5555550143 5555550198 'WhatChanged 4D Caller Route' updated pricid pricid 'CID priority route' Yes)
(FREEPBX_ROUTE_DESTINATION_CATEGORY=Ring_Groups run_change route-destination-ring-group change-route 5555550143 5555550198 'WhatChanged 4D Caller Route' updated destination destination Destination 'Ring Group 79042')
(FREEPBX_ROUTE_PRIVACYMAN=1 run_change route-privacy-manager change-route 5555550143 5555550198 'WhatChanged 4D Caller Route' updated privacyman privacyman 'Privacy Manager' Yes)
(FREEPBX_ROUTE_ALERTINFO_LABEL=Custom run_change route-alert-information change-route 5555550143 5555550198 'WhatChanged 4D Caller Route' updated alertinfo alertinfo 'Alert information' Custom)

run_change route-remove-caller-specific remove-route 5555550143 5555550198 'WhatChanged 4D Caller Route' removed description description Description 'WhatChanged 4D Caller Route'
run_change route-remove-base remove-route 5555550143 '' 'WhatChanged 4D Inbound Route Updated' removed description description Description 'WhatChanged 4D Inbound Route Updated'

cleanup_owned
wait_clean
echo 'Authenticated inbound-route lifecycle passed with owned destinations removed and a trusted-clean finish.'
