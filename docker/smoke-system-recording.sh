#!/bin/sh
# Exercise the authenticated System Recordings form in the disposable lab only.
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
BASE_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:8080}
export PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin"
case "$BASE_URL" in http://127.0.0.1:8080|http://localhost:8080|http://127.0.0.1:8081|http://localhost:8081) ;; *) echo 'Refusing non-lab FreePBX URL.' >&2; exit 2 ;; esac
compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
fixture() { FREEPBX_LAB_URL="$BASE_URL" python3 "$ROOT_DIR/docker/system-recording-form-fixture.py" "$1"; }

wait_for() {
  expression=$1
  attempts=0
  while [ "$attempts" -lt 180 ]; do
    if compose exec -T custom-watcher python -c "import json;s=json.load(open('/var/lib/pendingchanges-watcher/status.json'));assert $expression" >/dev/null 2>&1; then
      return 0
    fi
    attempts=$((attempts + 1))
    sleep 1
  done
  compose exec -T custom-watcher python - <<'PY'
import json,time
s=json.load(open('/var/lib/pendingchanges-watcher/status.json'))
print('pending='+str(s.get('need_reload'))+' baseline='+str(s.get('baseline_provenance',{}).get('state'))+' age='+str(int(time.time()-s.get('observed_at',0)))+' db_sources='+str(len(s.get('database_drift',{})))+' astdb='+str(bool(s.get('astdb_drift')))+' files='+str(bool(s.get('file_drift'))))
PY
  echo 'Timed out waiting for a fresh System Recordings watcher observation.' >&2
  return 1
}

observed_at() {
  compose exec -T custom-watcher python -c 'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["observed_at"])'
}

wait_newer() { previous=$1; wait_for "s.get('observed_at',0)>$previous"; }

clean_state='not s.get("need_reload") and not any(v.get("added") or v.get("removed") or v.get("updated") for v in s.get("database_drift",{}).values()) and not s.get("astdb_drift") and not s.get("file_drift") and not s.get("voicemail_drift") and s.get("baseline_provenance",{}).get("state")=="trusted"'
wait_clean() { wait_for "$clean_state"; }

apply_clean() {
  before=$(observed_at)
  "$ROOT_DIR/docker/apply-freepbx.sh" >/dev/null
  wait_for "s.get('observed_at',0)>$before and $clean_state"
}

cleanup_owned() {
  state=$(fixture state)
  case "$state" in
    *'owned_recording=true'*)
      before=$(observed_at)
      fixture delete >/dev/null
      wait_newer "$before"
      pending=$(compose exec -T custom-watcher python -c 'import json;print(int(json.load(open("/var/lib/pendingchanges-watcher/status.json")).get("need_reload",False)))')
      if [ "$pending" = 1 ]; then apply_clean; else wait_clean; fi
      ;;
    *) wait_clean ;;
  esac
}

finish() {
  result=$?
  trap - EXIT HUP INT TERM
  if [ "$result" -ne 0 ]; then
    if ! cleanup_owned; then
      echo 'Could not prove and remove the owned synthetic System Recording; lab state remains unknown.' >&2
    fi
  fi
  exit "$result"
}
trap finish EXIT HUP INT TERM

assert_semantic() {
  stage=$1
  compose exec -T custom-watcher python - "$stage" <<'PY'
import json,sys
stage=sys.argv[1]
s=json.load(open('/var/lib/pendingchanges-watcher/status.json'))
assert s.get('baseline_provenance',{}).get('state') == 'trusted'
assert s.get('need_reload') is True, 'the authenticated System Recordings handler was expected to request Apply Config'
db=s.get('database_drift',{})
assert set(db) == {'recordings'}, 'an unrelated database source changed'
groups=db['recordings']
assert not s.get('astdb_drift') and not s.get('file_drift') and not s.get('voicemail_drift'), 'an unrelated persistence source changed'
if stage == 'create':
    rows=groups.get('added',[])
    assert len(rows)==1 and rows[0].get('displayname')=='WhatChanged 4I Synthetic Recording'
    assert rows[0].get('description')=='Synthetic silent recording fixture'
elif stage == 'update':
    rows=groups.get('updated',[])
    assert len(rows)==1
    fields=rows[0].get('fields',{})
    assert fields.get('displayname') == {'before':'WhatChanged 4I Synthetic Recording','after':'WhatChanged 4I Synthetic Recording Updated'}
    assert fields.get('description') == {'before':'Synthetic silent recording fixture','after':'Updated synthetic silent recording fixture'}
elif stage == 'remove':
    rows=groups.get('removed',[])
    assert len(rows)==1 and rows[0].get('displayname')=='WhatChanged 4I Synthetic Recording Updated'
    assert rows[0].get('description')=='Updated synthetic silent recording fixture'
else:
    raise AssertionError('unknown lifecycle stage')
print('watcher source=recordings stage='+stage+' field_names=readable pending_apply=true unrelated_sources=none')
PY
}

assert_discovery() {
  case_name=$1
  stage=$2
  report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name")
  printf '%s' "$report" | DISCOVERY_STAGE="$stage" python3 -c '
import json,os,sys
r=json.load(sys.stdin)
stage=os.environ["DISCOVERY_STAGE"]
assert set(r) == {"changes","apply_config_pending","setting_appeared_immediately_effective","excluded_tables","ignored_runtime_tables","excluded_file_count"}
changes=r["changes"]
assert len(changes)==1 and changes[0].get("source")=="database" and changes[0].get("name")=="recordings"
change=changes[0]
assert set(change).issubset({"source","name","columns","added","removed","updated"})
assert set(change.get("columns",[])).issubset({"id","displayname","description","filename","fcode","fcode_pass","fcode_lang"})
expected={"create":(1,0,0),"update":(0,0,1),"remove":(0,1,0)}[stage]
assert (change.get("added",0),change.get("removed",0),change.get("updated",0))==expected
assert r["apply_config_pending"] is True
encoded=json.dumps(r,sort_keys=True)
for value in ("WhatChanged 4I","Synthetic silent","Updated synthetic","whatchanged-4i-silent","custom/",".wav","/sounds/","987654"):
    assert value not in encoded
print("discovery source=recordings columns="+",".join(change.get("columns",[]))+" stage="+stage+" apply_config_pending=true ids/names/paths/values=excluded")
'
}

run_case() {
  stage=$1
  action=$stage
  if [ "$stage" = remove ]; then action=delete; fi
  case_name="system-recording-${stage}-$(date +%s)"
  "$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null
  before=$(observed_at)
  fixture "$action"
  wait_newer "$before"
  assert_semantic "$stage"
  fixture "verify-$stage"
  assert_discovery "$case_name" "$stage"
  apply_clean
}

wait_for "($clean_state) and s.get('observed_at',0)>0 and __import__('time').time()-s['observed_at']<120"
fixture inspect
fixture state | grep -q 'owned_recording=false' || {
  echo 'An owned System Recording candidate exists; guarded cleanup is required before discovery.' >&2
  exit 1
}
run_case create
run_case update
run_case remove
fixture state | grep -q 'owned_recording=false'
wait_clean
echo 'Authenticated System Recordings lifecycle passed with owned metadata and synthetic audio absent at a trusted-clean finish.'
