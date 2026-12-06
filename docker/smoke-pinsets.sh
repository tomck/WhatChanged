#!/bin/sh
# Authenticated PIN Sets lifecycle using only ephemeral values in the disposable lab.
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
FREEPBX_LAB_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:8080}
case "$FREEPBX_LAB_URL" in http://127.0.0.1:8080|http://localhost:8080|http://127.0.0.1:8081|http://localhost:8081) ;; *) echo 'Refusing a URL outside the fixed disposable FreePBX lab endpoint.' >&2; exit 2 ;; esac
export FREEPBX_LAB_URL
RUN_TAG="pinsets-$(date +%s)"

compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
fixture() {
  action=$1; shift
  case "$action" in
    verify-page) FREEPBX_PINSETS_ACTION=$action FREEPBX_PINSETS_STAGE=${1:-} python3 "$ROOT_DIR/docker/pinsets-form-fixture.py" ;;
    verify-applied-state) FREEPBX_PINSETS_ACTION=$action FREEPBX_PINSETS_EXPECTED=${1:-} python3 "$ROOT_DIR/docker/pinsets-form-fixture.py" ;;
    *) FREEPBX_PINSETS_ACTION=$action python3 "$ROOT_DIR/docker/pinsets-form-fixture.py" ;;
  esac
}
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
 dirty=dirty or any((s.get('astdb_drift') or {}).get(k) for k in ('added','removed','updated'))
 dirty=dirty or bool(s.get('file_drift')) or bool(s.get('voicemail_drift'))
 fresh=time.time()-s.get('observed_at',0)<120
 if s.get('observed_at',0)>previous and fresh and s.get('baseline_provenance',{}).get('state')=='trusted' and not s.get('need_reload') and not dirty:
  count+=1; previous=s['observed_at']
  if count==2:
   print('newer trusted-clean watcher baseline confirmed'); break
 time.sleep(1)
else: raise SystemExit('PIN Sets case did not finish with two newer trusted-clean watcher observations.')
PY
}

wait_initial_clean() {
  before=$(observed_at)
  wait_clean_newer "$before"
}

needs_refresh() {
  compose exec -T custom-watcher python -c 'import json;s=json.load(open("/var/lib/pendingchanges-watcher/status.json"));d=s.get("database_drift",{});print(int(bool(s.get("need_reload") or any(any(v.get(k) for k in ("added","removed","updated")) for v in d.values()) or any((s.get("astdb_drift") or {}).get(k) for k in ("added","removed","updated")) or s.get("file_drift") or s.get("voicemail_drift"))))'
}

apply_clean() {
  before=$(observed_at)
  "$ROOT_DIR/docker/apply-freepbx.sh" >/dev/null
  wait_clean_newer "$before"
}

wait_exact_pending() {
  expected_db=$1; expected_astdb=$2; expected_files=$3; before=$4
  compose exec -T custom-watcher python - "$expected_db" "$expected_astdb" "$expected_files" "$before" <<'PY'
import json,sys,time
db_expected=set(filter(None,sys.argv[1].split(',')))
ast_expected=set(filter(None,sys.argv[2].split(',')))
file_expected=set(filter(None,sys.argv[3].split(',')))
before=float(sys.argv[4]); path='/var/lib/pendingchanges-watcher/status.json'; previous=before; count=0
for _ in range(240):
 s=json.load(open(path)); db=s.get('database_drift',{})
 active_db={name for name,value in db.items() if any(value.get(k) for k in ('added','removed','updated'))}
 ast=s.get('astdb_drift') or {}; active_ast=set()
 for kind in ('added','removed','updated'):
  for item in ast.get(kind,[]):
   family=item.get('family') or (item.get('identity') or {}).get('family')
   if family: active_ast.add(str(family))
 active_files=set((s.get('file_drift') or {}).keys())
 fresh=time.time()-s.get('observed_at',0)<120
 exact=active_db==db_expected and active_ast==ast_expected and active_files==file_expected
 if s.get('observed_at',0)>previous and fresh and exact and s.get('need_reload') is True and s.get('baseline_provenance',{}).get('state')=='trusted':
  count+=1; previous=s['observed_at']
  if count==2:
   print('two exact stable pending watcher observations confirmed'); break
 time.sleep(1)
else: raise SystemExit('PIN Sets watcher evidence was stale, uncertain, or outside the exact expected sources.')
PY
}

wait_owned_cleanup_pending() {
  before=$1
  compose exec -T custom-watcher python - "$before" <<'PY'
import json,sys,time
before=float(sys.argv[1]); path='/var/lib/pendingchanges-watcher/status.json'; previous=before; count=0
for _ in range(240):
 s=json.load(open(path)); db=s.get('database_drift',{})
 active_db={name for name,value in db.items() if any(value.get(k) for k in ('added','removed','updated'))}
 ast=s.get('astdb_drift') or {}; active_ast=set()
 for kind in ('added','removed','updated'):
  for item in ast.get(kind,[]):
   family=item.get('family') or (item.get('identity') or {}).get('family')
   if family: active_ast.add(str(family))
 active_files=set((s.get('file_drift') or {}).keys())
 exact=active_db.issubset({'pinsets'}) and active_ast.issubset({'PINSETS'}) and not active_files
 fresh=time.time()-s.get('observed_at',0)<120
 if s.get('observed_at',0)>previous and fresh and exact and s.get('need_reload') is True and s.get('baseline_provenance',{}).get('state')=='trusted':
  count+=1; previous=s['observed_at']
  if count==2:
   print('owner cleanup produced only bounded PIN Sets watcher sources'); break
 time.sleep(1)
else: raise SystemExit('PIN Sets cleanup watcher evidence was stale or outside the bounded sources.')
PY
}

assert_report() {
  case_name=$1; expected_db=$2; expected_columns=$3; expected_astdb=$4; expected_files=$5; pending=$6
  report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name")
  printf '%s' "$report" | EXPECTED_DB="$expected_db" EXPECTED_COLUMNS="$expected_columns" \
    EXPECTED_ASTDB="$expected_astdb" EXPECTED_FILES="$expected_files" \
    EXPECTED_PENDING="$pending" python3 -c '
import json,os,re,sys
r=json.load(sys.stdin); changes=r["changes"]
allowed={"source","name","family","path","state","key_shape","columns","added","removed","updated","excluded_added","excluded_removed"}
assert all(set(item)<=allowed for item in changes),[set(item)-allowed for item in changes]
assert "apply_config_pending" in r
db={item["name"] for item in changes if item.get("source")=="database"}
columns={field for item in changes if item.get("source")=="database" for field in item.get("columns",[])}
ast={item["family"] for item in changes if item.get("source")=="astdb"}
files={item["path"] for item in changes if item.get("source")=="file"}
assert db==set(filter(None,os.environ["EXPECTED_DB"].split(","))),(db,os.environ["EXPECTED_DB"])
assert set(filter(None,os.environ["EXPECTED_COLUMNS"].split(","))).issubset(columns),(columns,os.environ["EXPECTED_COLUMNS"])
assert ast==set(filter(None,os.environ["EXPECTED_ASTDB"].split(","))),(ast,os.environ["EXPECTED_ASTDB"])
assert files==set(filter(None,os.environ["EXPECTED_FILES"].split(","))),(files,os.environ["EXPECTED_FILES"])
assert r["apply_config_pending"] is (os.environ["EXPECTED_PENDING"]=="true")
encoded=json.dumps(r,sort_keys=True)
for private in ("WhatChanged 4O PIN Set","WhatChanged 4O PIN Set Updated","protected hmac-sha256:"):
 assert private not in encoded
assert not re.search(r"(?<![0-9])[0-9]{8,}(?![0-9])",encoded)
print("discovery database="+",".join(sorted(db))+" AstDB="+",".join(sorted(ast))+" generated="+",".join(sorted(files))+" columns="+",".join(sorted(columns))+" pending="+str(r["apply_config_pending"]).lower()+" values_and_identifiers=excluded")
'
}

verify_feedback_privacy() {
  compose exec -T custom-watcher python - <<'PY'
import json,os
p='/var/lib/pendingchanges-watcher/feedback.jsonl'
if os.path.isfile(p):
 for line in open(p):
  if 'WhatChanged 4O PIN Set' in line:
   raise SystemExit('PIN Sets description appeared in the feedback ledger.')
  event=json.loads(line)
  encoded=json.dumps(event,sort_keys=True)
  if 'protected hmac-sha256:' in encoded:
   raise SystemExit('A value fingerprint appeared in the feedback ledger.')
print('PIN Sets feedback export contains no description or value fingerprint.')
PY
}

cleanup_owned() {
  state=$(fixture owned-state 2>/dev/null || true)
  case "$state" in
    *owned=yes*)
      before=$(observed_at)
      fixture remove >/dev/null
      wait_owned_cleanup_pending "$before"
      if [ "$(needs_refresh)" = 1 ]; then apply_clean; else wait_clean_newer "$before"; fi
      ;;
  esac
}

finish() {
  result=$?; trap - EXIT HUP INT TERM
  if [ "$result" -ne 0 ]; then
    if ! cleanup_owned; then echo 'Could not verify owner-guarded PIN Sets cleanup in the disposable lab.' >&2; fi
  fi
  exit "$result"
}
trap finish EXIT HUP INT TERM

wait_initial_clean
fixture ensure-absent
fixture inventory

case_name="$RUN_TAG-create"
before=$(observed_at)
"$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null
fixture create
wait_exact_pending 'pinsets' '' '' "$before"
assert_report "$case_name" 'pinsets' 'pinsets_id,description,passwords,addtocdr' '' '' true
fixture verify-page create
verify_feedback_privacy

# Begin the post-Apply discovery case after the preceding lifecycle completes.
apply_case="$RUN_TAG-apply-create"
"$ROOT_DIR/docker/coverage-discovery" begin "$apply_case" >/dev/null
apply_clean
assert_report "$apply_case" '' '' 'PINSETS' '' false
fixture verify-applied-state present
fixture inventory

case_name="$RUN_TAG-update"
before=$(observed_at)
"$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null
fixture update
wait_exact_pending 'pinsets' '' '' "$before"
assert_report "$case_name" 'pinsets' 'description,passwords,addtocdr' '' '' true
fixture verify-page update
verify_feedback_privacy

apply_case="$RUN_TAG-apply-update"
"$ROOT_DIR/docker/coverage-discovery" begin "$apply_case" >/dev/null
apply_clean
assert_report "$apply_case" '' '' 'PINSETS' '' false
fixture verify-applied-state present

case_name="$RUN_TAG-remove"
before=$(observed_at)
"$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null
fixture remove
wait_exact_pending 'pinsets' 'PINSETS' '' "$before"
assert_report "$case_name" 'pinsets' 'pinsets_id,description,passwords,addtocdr' 'PINSETS' '' true
fixture verify-page remove
verify_feedback_privacy
apply_clean
fixture ensure-absent
wait_initial_clean
echo 'Authenticated PIN Sets create/update/remove passed; owned database and AstDB state is absent at a fresh trusted-clean baseline.'
