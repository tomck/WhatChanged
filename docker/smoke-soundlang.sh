#!/bin/sh
# Authenticated custom-language metadata lifecycle in the disposable lab.
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
FREEPBX_LAB_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:8080}
case "$FREEPBX_LAB_URL" in http://127.0.0.1:8080|http://localhost:8080|http://127.0.0.1:8081|http://localhost:8081) ;; *) echo 'Refusing a URL outside the fixed disposable FreePBX lab endpoint.' >&2; exit 2 ;; esac
export FREEPBX_LAB_URL
RUN_EPOCH=$(date +%s)
RUN_TAG="soundlang-$RUN_EPOCH"
RUN_TOKEN=$(printf '%s' "$RUN_EPOCH" | tr '0123456789' 'abcdefghij')
export FREEPBX_SOUNDLANG_CODE="wc4p-$RUN_EPOCH"
export FREEPBX_SOUNDLANG_DESCRIPTION="WhatChanged custom language $RUN_TOKEN"

compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
fixture() { FREEPBX_SOUNDLANG_ACTION=$1 python3 "$ROOT_DIR/docker/soundlang-form-fixture.py"; }
fixture_page() { FREEPBX_SOUNDLANG_ACTION=verify-page FREEPBX_SOUNDLANG_STAGE=$1 python3 "$ROOT_DIR/docker/soundlang-form-fixture.py"; }
observed_at() {
  compose exec -T custom-watcher python -c 'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json")).get("observed_at",0))'
}

wait_clean_newer() {
  before=$1
  compose exec -T custom-watcher python - "$before" <<'PY'
import json,sys,time
before=float(sys.argv[1]); path='/var/lib/pendingchanges-watcher/status.json'; previous=before; count=0
for _ in range(240):
 s=json.load(open(path)); d=s.get('database_drift',{})
 dirty=any(any(v.get(k) for k in ('added','removed','updated')) for v in d.values())
 a=s.get('astdb_drift') or {}; dirty=dirty or any(a.get(k) for k in ('added','removed','updated'))
 dirty=dirty or bool(s.get('file_drift')) or bool(s.get('voicemail_drift'))
 if s.get('observed_at',0)>previous and time.time()-s.get('observed_at',0)<120 and s.get('baseline_provenance',{}).get('state')=='trusted' and not s.get('need_reload') and not dirty:
  count+=1; previous=s['observed_at']
  if count==2:
   print('two newer trusted-clean watcher observations confirmed'); break
 time.sleep(1)
else: raise SystemExit('Sound Languages case did not finish with two newer trusted-clean observations.')
PY
}

wait_exact_state() {
  expected_db=$1; expected_fields=$2; expected_pending=$3; before=$4
  compose exec -T custom-watcher python - "$expected_db" "$expected_fields" "$expected_pending" "$before" <<'PY'
import json,sys,time
expected_db=set(filter(None,sys.argv[1].split(','))); expected_fields=set(filter(None,sys.argv[2].split(',')))
expected_pending=sys.argv[3]=='true'; before=float(sys.argv[4]); path='/var/lib/pendingchanges-watcher/status.json'; previous=before; count=0
for _ in range(240):
 s=json.load(open(path)); db=s.get('database_drift',{})
 active_db={name for name,value in db.items() if any(value.get(k) for k in ('added','removed','updated'))}
 fields=set()
 for name in active_db:
  changes=db[name]
  for kind in ('added','removed'):
   for row in changes.get(kind,[]): fields.update(row.keys())
  for row in changes.get('updated',[]): fields.update((row.get('fields') or {}).keys())
 ast=s.get('astdb_drift') or {}; ast_changed=any(ast.get(k) for k in ('added','removed','updated'))
 files=s.get('file_drift') or {}; voicemail=s.get('voicemail_drift') or []
 fresh=time.time()-s.get('observed_at',0)<120
 exact=active_db==expected_db and fields==expected_fields and not ast_changed and not files and not voicemail
 if s.get('observed_at',0)>previous and fresh and exact and bool(s.get('need_reload'))==expected_pending and s.get('baseline_provenance',{}).get('state')=='trusted':
  count+=1; previous=s['observed_at']
  if count==2:
   print('two exact stable watcher observations confirmed: sources='+','.join(sorted(active_db))+' fields='+','.join(sorted(fields))+' pending='+str(expected_pending).lower()); break
 time.sleep(1)
else: raise SystemExit('Sound Languages watcher evidence was stale or outside the exact expected sources/fields.')
PY
}

wait_initial_clean() { before=$(observed_at); wait_clean_newer "$before"; }

needs_refresh() {
  compose exec -T custom-watcher python -c 'import json;s=json.load(open("/var/lib/pendingchanges-watcher/status.json"));d=s.get("database_drift",{});print(int(bool(s.get("need_reload") or any(any(v.get(k) for k in ("added","removed","updated")) for v in d.values()) or any((s.get("astdb_drift") or {}).get(k) for k in ("added","removed","updated")) or s.get("file_drift") or s.get("voicemail_drift"))))'
}

apply_clean() {
  before=$(observed_at)
  "$ROOT_DIR/docker/apply-freepbx.sh" >/dev/null
  wait_clean_newer "$before"
}

begin_case() { "$ROOT_DIR/docker/coverage-discovery" begin "$1" --module soundlang >/dev/null; }

assert_report() {
  case_name=$1; expected_db=$2; expected_columns=$3; expected_pending=$4
  report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name" --module soundlang)
  printf '%s' "$report" | EXPECTED_DB="$expected_db" EXPECTED_COLUMNS="$expected_columns" EXPECTED_PENDING="$expected_pending" python3 -c '
import json,os,re,sys
r=json.load(sys.stdin); changes=r["changes"]
allowed={"source","name","family","path","state","key_shape","columns","added","removed","updated","excluded_added","excluded_removed"}
assert all(set(item)<=allowed for item in changes)
db={item["name"] for item in changes if item.get("source")=="database"}
columns={field for item in changes if item.get("source")=="database" for field in item.get("columns",[])}
ast={item["family"] for item in changes if item.get("source")=="astdb"}
files={item["path"] for item in changes if item.get("source")=="file"}
assert db==set(filter(None,os.environ["EXPECTED_DB"].split(","))),(db,os.environ["EXPECTED_DB"])
assert set(filter(None,os.environ["EXPECTED_COLUMNS"].split(",")))==columns,(columns,os.environ["EXPECTED_COLUMNS"])
assert not ast and not files,(ast,files)
assert r["apply_config_pending"] is (os.environ["EXPECTED_PENDING"]=="true")
assert r["setting_appeared_immediately_effective"] is (bool(changes) and os.environ["EXPECTED_PENDING"]=="false")
encoded=json.dumps(r,sort_keys=True)
for private in ("WhatChanged custom language","protected hmac-sha256:"):
 assert private not in encoded
assert not re.search(r"(?<![0-9])[0-9]{8,}(?![0-9])",encoded)
print("discovery database="+",".join(sorted(db))+" fields="+",".join(sorted(columns))+" AstDB=none files=none pending="+str(r["apply_config_pending"]).lower()+" identifiers_and_values=excluded")
'
}

verify_feedback_privacy() {
  compose exec -T custom-watcher python - <<'PY'
import json,os
p='/var/lib/pendingchanges-watcher/feedback.jsonl'
if os.path.isfile(p):
 for line in open(p):
  if 'WhatChanged custom language' in line:
   raise SystemExit('Custom-language description appeared in the feedback ledger.')
  event=json.loads(line); encoded=json.dumps(event,sort_keys=True)
  if 'protected hmac-sha256:' in encoded:
   raise SystemExit('A value fingerprint appeared in the feedback ledger.')
print('Sound Languages feedback export contains no description or value fingerprint.')
PY
}

cleanup_owned() {
  state=$(fixture owned-state 2>/dev/null || true)
  case "$state" in
    *owned=yes*)
      fixture remove >/dev/null
      if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_initial_clean; fi
      ;;
  esac
}

finish() {
  result=$?; trap - EXIT HUP INT TERM
  if [ "$result" -ne 0 ]; then
    if ! cleanup_owned; then echo 'Could not verify owner-guarded Sound Languages cleanup in the disposable lab.' >&2; fi
  fi
  exit "$result"
}
trap finish EXIT HUP INT TERM

wait_initial_clean
fixture ensure-absent
fixture inventory

case_name="$RUN_TAG-create"
before=$(observed_at)
begin_case "$case_name"
fixture create
wait_exact_state 'soundlang_customlangs' 'description,id,language' false "$before"
assert_report "$case_name" 'soundlang_customlangs' 'description,id,language' false
fixture_page create
verify_feedback_privacy

case_name="$RUN_TAG-update"
before=$(observed_at)
begin_case "$case_name"
fixture update
wait_exact_state 'soundlang_customlangs' 'description,id,language' false "$before"
assert_report "$case_name" 'soundlang_customlangs' 'description' false
fixture_page update
verify_feedback_privacy

case_name="$RUN_TAG-remove"
before=$(observed_at)
begin_case "$case_name"
fixture remove
wait_exact_state '' '' false "$before"
assert_report "$case_name" 'soundlang_customlangs' 'description,id,language' false
fixture_page clean
verify_feedback_privacy
fixture ensure-absent
wait_initial_clean
echo 'Authenticated custom-language metadata create/update/remove passed; no default, package, prompt, AstDB, or generated configuration change was observed.'
