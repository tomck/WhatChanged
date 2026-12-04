#!/bin/sh
# Authenticated, owner-guarded Conferences lifecycle in the fixed disposable lab.
set -eu
ROOT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
BASE_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:8080}
RUN_TAG="conference-$(date +%s)"
ROOM=799421
NAME='WhatChanged synthetic conference'
UPDATED="$NAME Updated"
export PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin"
case "$BASE_URL" in http://127.0.0.1:8080|http://localhost:8080|http://127.0.0.1:8081|http://localhost:8081) ;; *) echo 'Refusing a URL outside the fixed disposable FreePBX lab endpoint.' >&2; exit 2 ;; esac
compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
fixture() { FREEPBX_LAB_URL="$BASE_URL" python3 "$ROOT_DIR/docker/conference-form-fixture.py" "$@"; }
observed_at() { compose exec -T custom-watcher python -c 'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["observed_at"])'; }
clean_state='not s["need_reload"] and not any(v.get("added") or v.get("removed") or v.get("updated") for v in s.get("database_drift",{}).values()) and not any((s.get("astdb_drift") or {}).get(k) for k in ("added","removed","updated")) and not s.get("file_drift") and not s.get("voicemail_drift") and s.get("baseline_provenance",{}).get("state")=="trusted"'
wait_for() {
  expression=$1; attempts=0
  while [ "$attempts" -lt 180 ]; do
    if compose exec -T custom-watcher python -c "import json,time;s=json.load(open('/var/lib/pendingchanges-watcher/status.json'));assert $expression" >/dev/null 2>&1; then return 0; fi
    attempts=$((attempts + 1)); sleep 1
  done
  echo 'Timed out waiting for exact conference watcher evidence; state remains unknown.' >&2
  return 1
}
wait_newer() { wait_for "s.get('observed_at',0)>$1 and time.time()-s.get('observed_at',0)<120"; }
wait_clean() { wait_for "$clean_state and time.time()-s.get('observed_at',0)<120"; }
apply_clean() {
  before=$(observed_at)
  "$ROOT_DIR/docker/apply-freepbx.sh" >/dev/null
  wait_for "s.get('observed_at',0)>$before and $clean_state and time.time()-s.get('observed_at',0)<120"
}
needs_refresh() {
  compose exec -T custom-watcher python -c 'import json;s=json.load(open("/var/lib/pendingchanges-watcher/status.json"));d=s.get("database_drift",{});print(int(s.get("need_reload") or any(any(p.get(k) for k in ("added","removed","updated")) for p in d.values()) or any((s.get("astdb_drift") or {}).get(k) for k in ("added","removed","updated")) or s.get("file_drift") or s.get("voicemail_drift")))'
}
assert_sources() {
  expected_kind=$1; required_astdb=$2
  first_observation=$(observed_at); attempts=0
  while [ "$attempts" -lt 180 ]; do
    families=$(compose exec -T custom-watcher python - "$first_observation" "$required_astdb" <<'PY' 2>/dev/null
import json,sys
minimum=float(sys.argv[1])
required_astdb=sys.argv[2]=='1'
s=json.load(open('/var/lib/pendingchanges-watcher/status.json'))
import time
assert s.get('observed_at',0)>minimum and time.time()-s.get('observed_at',0)<120
d=s.get('database_drift',{})
active={name for name,parts in d.items() if any(parts.get(k) for k in ('added','removed','updated'))}
assert active=={'meetme'},active
ast=s.get('astdb_drift') or {}
families={str(row.get('key','')).split('/')[1] for op in ('added','removed','updated') for row in ast.get(op,[])}
assert families<={'CONFERENCE'},families
assert not required_astdb or families=={'CONFERENCE'},families
assert not required_astdb or any(ast.get(op) for op in ('added','removed','updated'))
assert not s.get('file_drift') and not s.get('voicemail_drift')
assert s.get('need_reload') is True
assert s.get('baseline_provenance',{}).get('state')=='trusted'
print(','.join(sorted(families)))
PY
    ) && {
      echo "watcher sources=meetme AstDB=${families:-none} operation=$expected_kind" >&2
      printf '%s' "$families"
      return 0
    }
    attempts=$((attempts + 1)); sleep 1
  done
  echo 'Timed out waiting for a later stable watcher observation with exact conference evidence.' >&2
  return 1
}
assert_report() {
  case_name=$1; expected=$2; columns=$3; expected_astdb=$4
  report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name")
  printf '%s' "$report" | FORBIDDEN="$ROOM|WhatChanged synthetic conference|3141|271828|conference-secret|media-secret" EXPECTED="$expected" COLUMNS="$columns" EXPECTED_ASTDB="$expected_astdb" python3 -c '
import json,os,sys
r=json.load(sys.stdin);encoded=json.dumps(r,sort_keys=True).lower()
assert not any(v.lower() in encoded for v in os.environ["FORBIDDEN"].split("|"))
db={x["name"]:x for x in r["changes"] if x.get("source")=="database"}
assert set(db)==set(filter(None,os.environ["EXPECTED"].split(","))),(db,os.environ["EXPECTED"])
cols={c for x in db.values() for c in x.get("columns",[])}
assert set(filter(None,os.environ["COLUMNS"].split(","))).issubset(cols),(cols,os.environ["COLUMNS"])
families={x.get("family") for x in r["changes"] if x.get("source")=="astdb"}
assert families<={"CONFERENCE"},families
assert families==set(filter(None,os.environ["EXPECTED_ASTDB"].split(","))),(families,os.environ["EXPECTED_ASTDB"])
assert r["apply_config_pending"] is True
print("discovery sources="+",".join(sorted(db))+" changed_fields="+",".join(sorted(cols))+" AstDB="+(",".join(sorted(families)) or "none")+" values_and_identifiers=excluded apply_pending=true")'
}
begin_case() { case_name="$RUN_TAG-$1"; before=$(observed_at); "$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null; }
cleanup_owned() {
  state=$(fixture state)
  case "$state" in *owned_conference=true*)
    before=$(observed_at); fixture remove >/dev/null; wait_newer "$before"
    if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean; fi
    ;;
  esac
}
finish() {
  result=$?; trap - EXIT HUP INT TERM
  if [ "$result" -ne 0 ]; then
    if ! cleanup_owned; then echo 'Could not verify owner-only conference cleanup; inspect only the disposable Docker lab.' >&2; fi
  fi
  exit "$result"
}
trap finish EXIT HUP INT TERM

wait_clean
fixture ensure-absent
fixture inventory
run_case() {
  stage=$1; op=$2; expected_columns=$3; page_action=$4
  required_astdb=0
  case "$stage" in create|remove) required_astdb=1 ;; esac
  begin_case "$stage"
  fixture "$op"
  wait_newer "$before"
  actual_astdb=$(assert_sources "$stage" "$required_astdb")
  assert_report "$case_name" meetme "$expected_columns" "$actual_astdb"
  if [ -n "$page_action" ]; then fixture "$page_action"; fi
  if [ "$(needs_refresh)" = 1 ]; then apply_clean; else echo 'Conference form write did not request Apply Config.' >&2; return 1; fi
}
run_case create create 'exten,options,userpin,adminpin,description,joinmsg_id,music,users,language,timeout' verify-create
fixture inventory-edit
run_case update update 'description,users' verify-update
run_case remove remove 'exten,options,userpin,adminpin,description,joinmsg_id,music,users,language,timeout' verify-remove
fixture verify-absent
wait_clean
echo 'Authenticated Conferences create/update/remove lifecycle passed; the synthetic conference is absent and the watcher is fresh, trusted, and clean.'
