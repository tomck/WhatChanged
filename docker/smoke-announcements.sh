#!/bin/sh
# Authenticated Announcements lifecycle in the fixed disposable FreePBX lab.
set -eu
ROOT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
BASE_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:8080}
EXTENSION=79074
EXTENSION_NAME='WhatChanged 4L Internal Target'
ANNOUNCEMENT_NAME='WhatChanged 4L Synthetic Announcement'
ANNOUNCEMENT_UPDATED="$ANNOUNCEMENT_NAME Updated"
RECORDING_NAME='WhatChanged 4I Synthetic Recording'
RECORDING_UPDATED="$RECORDING_NAME Updated"
RECORDING_BASE='whatchanged-4i-silent'
RECORDING_REF='custom/whatchanged-4i-silent'
DESTINATION="from-did-direct,$EXTENSION,1"
export PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin"
case "$BASE_URL" in http://127.0.0.1:8080|http://localhost:8080|http://127.0.0.1:8081|http://localhost:8081) ;; *) echo 'Refusing a URL outside the fixed disposable FreePBX lab.' >&2; exit 2 ;; esac
compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
fixture() { FREEPBX_LAB_URL="$BASE_URL" python3 "$ROOT_DIR/docker/announcement-form-fixture.py" "$@"; }
recording_fixture() { FREEPBX_LAB_URL="$BASE_URL" python3 "$ROOT_DIR/docker/system-recording-form-fixture.py" "$@"; }
observed_at() { compose exec -T custom-watcher python -c 'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["observed_at"])'; }
clean_state='not s["need_reload"] and not any(v.get("added") or v.get("removed") or v.get("updated") for v in s.get("database_drift",{}).values()) and not any((s.get("astdb_drift") or {}).get(k) for k in ("added","removed","updated")) and not s.get("file_drift") and not s.get("voicemail_drift") and s.get("baseline_provenance",{}).get("state")=="trusted"'
wait_for() {
  expression=$1; attempts=0
  while [ "$attempts" -lt 180 ]; do
    if compose exec -T custom-watcher python -c "import json,time;s=json.load(open('/var/lib/pendingchanges-watcher/status.json'));assert $expression" >/dev/null 2>&1; then return 0; fi
    attempts=$((attempts + 1)); sleep 1
  done
  echo 'Timed out waiting for exact Announcements watcher evidence; state remains unknown.' >&2
  return 1
}
wait_clean() { wait_for "$clean_state and time.time()-s.get('observed_at',0)<120"; }
apply_clean() {
  before=$(observed_at)
  "$ROOT_DIR/docker/apply-freepbx.sh" >/dev/null
  wait_for "s.get('observed_at',0)>$before and $clean_state and time.time()-s.get('observed_at',0)<120"
}
need_reload() {
  compose exec -T custom-watcher python -c 'import json;s=json.load(open("/var/lib/pendingchanges-watcher/status.json"));d=s.get("database_drift",{});a=s.get("astdb_drift") or {};print(int(s.get("need_reload") or any(p.get(k) for p in d.values() for k in ("added","removed","updated")) or any(a.get(k) for k in ("added","removed","updated")) or s.get("file_drift") or s.get("voicemail_drift")))'
}
wait_exact_observation() {
  minimum=$1; expected=$2; expected_families=$3
  compose exec -T custom-watcher python - "$minimum" "$expected" "$expected_families" <<'PY'
import json,sys,time
minimum=float(sys.argv[1]); expected=set(filter(None,sys.argv[2].split(',')))
families_expected=set(filter(None,sys.argv[3].split(',')))
path='/var/lib/pendingchanges-watcher/status.json'; deadline=time.time()+180
last_observed=0; prior=None; stable=0
while time.time()<deadline:
 try:
  s=json.load(open(path)); observed=float(s.get('observed_at',0))
  if observed<=minimum or observed<=last_observed or time.time()-observed>=120:
   time.sleep(1); continue
  last_observed=observed; db=s.get('database_drift',{})
  active={name for name,parts in db.items() if any(parts.get(k) for k in ('added','removed','updated'))}
  ast=s.get('astdb_drift') or {}
  families={str(row.get('key','')).split('/')[1] for op in ('added','removed','updated') for row in ast.get(op,[])}
  assert active==expected and families==families_expected
  assert not s.get('file_drift') and not s.get('voicemail_drift')
  assert s.get('need_reload') is True and s.get('baseline_provenance',{}).get('state')=='trusted'
  signature=(tuple(sorted(active)),tuple(sorted(families)),tuple((name,tuple((op,len(db[name].get(op,[]))) for op in ('added','removed','updated'))) for name in sorted(active)))
  if signature==prior: stable+=1
  else: prior=signature; stable=1
  if stable>=2:
   print('watcher sources='+','.join(sorted(active))+' AstDB='+(','.join(sorted(families)) or 'none')+' stable_observations=2 pending_apply=true')
   sys.exit(0)
 except (AssertionError,KeyError,TypeError,ValueError):
  prior=None; stable=0
 time.sleep(1)
raise SystemExit('Timed out waiting for two newer matching Announcements watcher observations.')
PY
}
assert_semantic() {
  stage=$1
  compose exec -T custom-watcher python - "$stage" <<'PY'
import json,sys
stage=sys.argv[1]; s=json.load(open('/var/lib/pendingchanges-watcher/status.json'))
assert s.get('need_reload') is True and s.get('baseline_provenance',{}).get('state')=='trusted'
db=s.get('database_drift',{}); assert set(db)=={'announcement'}
assert not s.get('astdb_drift') and not s.get('file_drift') and not s.get('voicemail_drift')
groups=db['announcement'];
if stage=='create':
 rows=groups.get('added',[]); assert len(rows)==1
 row=rows[0];
 print('announcement_create evidence description_matches=%s allow_skip_is_false=%s protected_fields_redacted=%s'%(row.get('description')=='WhatChanged 4L Synthetic Announcement',str(row.get('allow_skip','')) in ('0',''),row.get('announcement_id')=='[redacted]' and row.get('recording_id')=='[redacted]' and row.get('post_dest')=='[redacted]'))
 assert row.get('description')=='WhatChanged 4L Synthetic Announcement'
 assert str(row.get('allow_skip','')) in ('0','')
 assert row.get('announcement_id')=='[redacted]' and row.get('recording_id')=='[redacted]' and row.get('post_dest')=='[redacted]'
elif stage=='update':
 rows=groups.get('updated',[]); assert len(rows)==1; fields=rows[0].get('fields',{})
 assert fields.get('description')=={'before':'WhatChanged 4L Synthetic Announcement','after':'WhatChanged 4L Synthetic Announcement Updated'}
 assert str(fields.get('allow_skip',{}).get('before'))=='0' and str(fields.get('allow_skip',{}).get('after'))=='1'
 assert rows[0].get('key')=='[redacted]'
elif stage=='remove':
 rows=groups.get('removed',[]); assert len(rows)==1
 assert rows[0].get('description')=='WhatChanged 4L Synthetic Announcement Updated'
 assert rows[0].get('announcement_id')=='[redacted]' and rows[0].get('recording_id')=='[redacted]' and rows[0].get('post_dest')=='[redacted]'
else: raise AssertionError('unknown stage')
encoded=json.dumps(groups,sort_keys=True)
for private in ('79074','from-did-direct','whatchanged-4i-silent','custom/','/sounds/','.wav'):
 assert private not in encoded
print('watcher semantic source=announcement stage='+stage+' protected_fields=redacted readable_description_and_skip_policy=true')
PY
}
assert_report() {
  case_name=$1; expected_source=$2; stage=$3; forbidden=$4
  report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name")
  printf '%s' "$report" | EXPECT_SOURCE="$expected_source" STAGE="$stage" FORBIDDEN="$forbidden" python3 -c '
import json,os,sys
r=json.load(sys.stdin); changes=r["changes"]
assert len(changes)==1 and changes[0].get("source")=="database"
item=changes[0]; assert item.get("name")==os.environ["EXPECT_SOURCE"]
assert set(item).issubset({"source","name","columns","added","removed","updated"})
stage=os.environ["STAGE"]
if stage in ("announcement-create","announcement-update","announcement-remove"):
 expected={"announcement-create":(1,0,0),"announcement-update":(0,0,1),"announcement-remove":(0,1,0)}[stage]
 required={"announcement_id","description","recording_id","allow_skip","post_dest","return_ivr","noanswer","repeat_msg"} if stage!="announcement-update" else {"description","allow_skip"}
else:
 expected={"recording-create":(1,0,0),"recording-remove":(0,1,0)}[stage]
 required={"id","displayname","description","filename"}
assert (item.get("added",0),item.get("removed",0),item.get("updated",0))==expected
assert required.issubset(set(item.get("columns",[]))),(required,item.get("columns"))
assert r["apply_config_pending"] is True
encoded=json.dumps(r,sort_keys=True).lower()
assert not any(value.lower() in encoded for value in filter(None,os.environ["FORBIDDEN"].split("|")))
assert not any(x.get("source")=="file" for x in changes)
print("discovery source="+item["name"]+" fields="+",".join(sorted(item.get("columns",[])))+" stage="+stage+" ids/values/paths=excluded apply_pending=true")'
}
assert_support_report() {
  case_name=$1; stage=$2
  report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name")
  printf '%s' "$report" | STAGE="$stage" python3 -c '
import json,os,sys
r=json.load(sys.stdin); stage=os.environ["STAGE"]
sources={x.get("name") for x in r["changes"] if x.get("source")=="database"}
assert sources=={"devices","sip","users"},sources
families={x.get("family") for x in r["changes"] if x.get("source")=="astdb"}
assert families=={"AMPUSER","CW","DEVICE"},families
assert r["apply_config_pending"] is True
encoded=json.dumps(r,sort_keys=True).lower()
for value in ("79074","whatchanged 4l","from-did-direct"):
 assert value not in encoded
print("discovery sources=devices,sip,users fields=bounded AstDB=AMPUSER,CW,DEVICE stage="+stage+" identifiers_and_values=excluded apply_pending=true")'
}
begin_case() {
  case_name="announcements-$1-$(date +%s)"
  before=$(observed_at)
  "$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null
}
cleanup_owned() {
  state=$(fixture state)
  case "$state" in *owned_announcement=true*)
    before=$(observed_at); fixture remove >/dev/null; wait_for "s.get('observed_at',0)>$before"
    if [ "$(need_reload)" = 1 ]; then apply_clean; else wait_clean; fi
    ;;
  esac
  state=$(fixture state)
  case "$state" in *owned_recording=true*)
    before=$(observed_at); fixture remove-recording >/dev/null; wait_for "s.get('observed_at',0)>$before"
    if [ "$(need_reload)" = 1 ]; then apply_clean; else wait_clean; fi
    ;;
  esac
  state=$(fixture state)
  case "$state" in *owned_support=true*)
    before=$(observed_at); fixture remove-support >/dev/null; wait_for "s.get('observed_at',0)>$before"
    if [ "$(need_reload)" = 1 ]; then apply_clean; else wait_clean; fi
    ;;
  esac
  recover_orphaned_support_astdb
}
recover_orphaned_support_astdb() {
  before=$(observed_at)
  recovery=$(fixture cleanup-orphaned-support-astdb)
  case "$recovery" in
    *orphaned_support_astdb_removed=true*)
      wait_for "s.get('observed_at',0)>$before"
      apply_clean
      ;;
  esac
}
finish() {
  result=$?; trap - EXIT HUP INT TERM
  if [ "$result" -ne 0 ]; then
    if ! cleanup_owned; then echo 'Could not verify owner-only Announcement fixture cleanup; inspect only the disposable Docker lab.' >&2; fi
  fi
  exit "$result"
}
trap finish EXIT HUP INT TERM

recover_orphaned_support_astdb
wait_clean
fixture ensure-absent
recording_fixture inspect

# Each prerequisite write has its own discovery case and trusted-clean refresh.
begin_case support-create
fixture create-support
wait_exact_observation "$before" 'devices,sip,users' 'AMPUSER,CW,DEVICE'
assert_support_report "$case_name" support-create
apply_clean

begin_case recording-create
fixture create-recording
wait_exact_observation "$before" recordings ''
assert_report "$case_name" recordings recording-create "$RECORDING_NAME|$RECORDING_UPDATED|$RECORDING_BASE|$RECORDING_REF|.wav|/sounds/|$EXTENSION|$DESTINATION"
recording_fixture verify-create
apply_clean

fixture inventory-add

run_announcement_case() {
  stage=$1; action=$2; source_stage=$3; page_stage=$4
  begin_case "$stage"
  fixture "$action"
  wait_exact_observation "$before" announcement ''
  assert_report "$case_name" announcement "announcement-$stage" "$ANNOUNCEMENT_NAME|$ANNOUNCEMENT_UPDATED|$RECORDING_NAME|$RECORDING_UPDATED|$RECORDING_BASE|$RECORDING_REF|.wav|/sounds/|$DESTINATION|$EXTENSION"
  assert_semantic "$source_stage"
  fixture "$page_stage"
  apply_clean
}
run_announcement_case create create create verify-create
fixture inventory-edit
run_announcement_case update update update verify-update
run_announcement_case remove remove remove verify-remove

begin_case recording-remove
before=$(observed_at)
fixture remove-recording
wait_exact_observation "$before" recordings ''
assert_report "$case_name" recordings recording-remove "$RECORDING_NAME|$RECORDING_UPDATED|$RECORDING_BASE|$RECORDING_REF|.wav|/sounds/|$EXTENSION|$DESTINATION"
apply_clean

begin_case support-remove
before=$(observed_at)
fixture remove-support
wait_exact_observation "$before" 'devices,sip,users' 'AMPUSER,CW,DEVICE'
assert_support_report "$case_name" support-remove
apply_clean

fixture verify-absent
wait_clean
echo 'Authenticated Announcements lifecycle passed; owned Announcement, recording, media file, extension, and AstDB are absent at a fresh trusted-clean finish.'
