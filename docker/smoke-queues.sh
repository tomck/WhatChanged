#!/bin/sh
# Authenticated Queue coverage on the disposable FreePBX Docker lab.
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
BASE_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:8080}
RUN_TAG="queue-form-$(date +%s)"
export PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin"
case "$BASE_URL" in http://127.0.0.1:8080|http://localhost:8080|http://127.0.0.1:8081|http://localhost:8081) ;; *) echo 'Refusing a URL outside the fixed disposable FreePBX lab endpoint.' >&2; exit 2 ;; esac
compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
fixture() {
  FREEPBX_LAB_URL="$BASE_URL" FREEPBX_QUEUE_ACTION="$1" \
    python3 "$ROOT_DIR/docker/queue-form-fixture.py"
}
observed_at() {
  compose exec -T custom-watcher python -c 'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["observed_at"])'
}
clean_state='not s["need_reload"] and not any(v.get("added") or v.get("removed") or v.get("updated") for v in s["database_drift"].values()) and not s["astdb_drift"] and not s["file_drift"] and not s.get("voicemail_drift") and s.get("baseline_provenance",{}).get("state")=="trusted"'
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
  compose exec -T custom-watcher python -c 'import json;s=json.load(open("/var/lib/pendingchanges-watcher/status.json"));print("pending="+str(s.get("need_reload"))+" provenance="+str(s.get("baseline_provenance",{}).get("state"))+" tables="+str(len(s.get("database_drift",{}))))'
  echo 'Timed out waiting for a newer Queue watcher observation.' >&2
  return 1
}
wait_clean() { wait_for "$clean_state and time.time()-s.get(\"observed_at\",0)<120"; }
wait_newer() { wait_for "s.get('observed_at',0)>$1"; }
apply_clean() {
  before=$(observed_at)
  "$ROOT_DIR/docker/apply-freepbx.sh" >/dev/null
  wait_for "s.get('observed_at',0)>$before and $clean_state and time.time()-s.get('observed_at',0)<120"
}
wait_stable_support_extensions() {
  before=$1
  compose exec -T custom-watcher python - "$before" <<'PY'
import json,sys,time
before=float(sys.argv[1]); previous=before; fingerprint=None; count=0
path='/var/lib/pendingchanges-watcher/status.json'
for _ in range(240):
 s=json.load(open(path)); observed=float(s.get('observed_at',0))
 db=s.get('database_drift') or {}
 active={name for name,parts in db.items() if any(parts.get(kind) for kind in ('added','removed','updated'))}
 ast=s.get('astdb_drift') or {}
 families={str(item.get('key','')).split('/')[1] for kind in ('added','removed','updated') for item in ast.get(kind,[]) if str(item.get('key','')).startswith('/')}
 exact=(active=={'devices','sip','users'} and families=={'AMPUSER','CW','DEVICE'}
        and s.get('need_reload') and s.get('baseline_provenance',{}).get('state')=='trusted'
        and not s.get('file_drift') and not s.get('voicemail_drift')
        and time.time()-observed<120)
 if observed>previous:
  previous=observed
  current=json.dumps({'database':db,'astdb':ast},sort_keys=True,separators=(',',':')) if exact else None
  if current is not None and current==fingerprint: count+=1
  elif current is not None: fingerprint=current; count=1
  else: fingerprint=None; count=0
  if count==4:
   print('four identical support-extension watcher observations confirmed'); break
 time.sleep(1)
else: raise SystemExit('Queue support-extension evidence did not stabilize before Apply Config.')
PY
}
apply_stable_clean() {
  before=$(observed_at)
  "$ROOT_DIR/docker/apply-freepbx.sh" >/dev/null
  compose exec -T custom-watcher python - "$before" <<'PY'
import json,sys,time
before=float(sys.argv[1]); previous=before; count=0
path='/var/lib/pendingchanges-watcher/status.json'
for _ in range(240):
 s=json.load(open(path)); observed=float(s.get('observed_at',0))
 db=s.get('database_drift') or {}; ast=s.get('astdb_drift') or {}
 dirty=any(any(parts.get(kind) for kind in ('added','removed','updated')) for parts in db.values())
 dirty=dirty or any(ast.get(kind) for kind in ('added','removed','updated'))
 clean=(not s.get('need_reload') and not dirty and not s.get('file_drift')
        and not s.get('voicemail_drift') and s.get('baseline_provenance',{}).get('state')=='trusted'
        and time.time()-observed<120)
 if observed>previous:
  previous=observed; count=count+1 if clean else 0
  if count==4:
   print('four consecutive trusted-clean support-extension observations confirmed'); break
 time.sleep(1)
else: raise SystemExit('Queue support-extension baseline did not remain clean after Apply Config.')
PY
}
queue_fixture_cleanup() {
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
    if ! queue_fixture_cleanup; then
      echo 'Could not verify owner-only Queue fixture cleanup; inspect only the disposable Docker lab.' >&2
    fi
  fi
  exit "$result"
}
trap finish EXIT HUP INT TERM

wait_for "($clean_state) and time.time()-s.get('observed_at',0)<120"
fixture ensure-absent
fixture inventory

# The extension exists only as an owned static-member and failover target.
before=$(observed_at)
case_name="$RUN_TAG-support-extension"
"$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null
fixture prepare-extension
wait_stable_support_extensions "$before"
support_report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name")
  printf '%s' "$support_report" | FORBIDDEN='79050|79051|79052|WhatChanged 4E' python3 -c '
import json,os,sys
r=json.load(sys.stdin); encoded=json.dumps(r,sort_keys=True)
assert not any(part in encoded for part in os.environ["FORBIDDEN"].split("|"))
assert r["apply_config_pending"]
print("synthetic destination support-extension evidence remained redacted")
'
apply_stable_clean
fixture verify-destination

assert_report() {
  case_name=$1
  expected_sources=$2
  expected_columns=$3
  expected_astdb=${4:-}
  report=$("$ROOT_DIR/docker/coverage-discovery" compare "$case_name")
  pending=$(compose exec -T custom-watcher python -c 'import json;print(int(json.load(open("/var/lib/pendingchanges-watcher/status.json")).get("need_reload",False)))')
  printf '%s' "$report" | FORBIDDEN='79050|79051|79052|WhatChanged 4E|lab@example.invalid' \
    EXPECTED_SOURCES="$expected_sources" EXPECTED_COLUMNS="$expected_columns" \
    EXPECTED_ASTDB="$expected_astdb" EXPECTED_PENDING="$pending" python3 -c '
import json,os,sys
r=json.load(sys.stdin);encoded=json.dumps(r,sort_keys=True)
assert not any(part in encoded for part in os.environ["FORBIDDEN"].split("|"))
items=[c for c in r["changes"] if c.get("source")=="database" and c.get("name") in os.environ["EXPECTED_SOURCES"].split(",")]
assert items,"expected Queue persistence source was absent"
sources={c["name"] for c in items}
assert sources==set(os.environ["EXPECTED_SOURCES"].split(","))
columns=set()
for item in items: columns.update(item.get("columns",[]))
assert set(filter(None,os.environ["EXPECTED_COLUMNS"].split(","))).issubset(columns)
astdb={c.get("family") for c in r["changes"] if c.get("source")=="astdb"}
expected_astdb=set(filter(None,os.environ["EXPECTED_ASTDB"].split(",")))
assert astdb==expected_astdb,(astdb,expected_astdb)
assert r["apply_config_pending"] is (os.environ["EXPECTED_PENDING"]=="1")
print("discovery sources="+",".join(sorted(sources))+" columns="+",".join(sorted(columns))+" astdb="+",".join(sorted(astdb))+" apply_config_pending="+str(r["apply_config_pending"]).lower()+" identifiers_and_values=excluded")
'
}

assert_observation() {
  expected_sources=$1
  expected_keywords=$2
  expected_astdb=${3:-}
  attempts=0
  while [ "$attempts" -lt 90 ]; do
    if compose exec -T custom-watcher python - "$expected_sources" "$expected_keywords" "$expected_astdb" <<'PY' >/dev/null 2>&1
import json,sys
expected_sources=set(sys.argv[1].split(','))
expected_keywords=set(filter(None,sys.argv[2].split(',')))
expected_astdb=set(filter(None,sys.argv[3].split(',')))
s=json.load(open('/var/lib/pendingchanges-watcher/status.json'))
db=s.get('database_drift',{})
active={name for name,parts in db.items() if any(parts.get(kind) for kind in ('added','removed','updated'))}
assert active==expected_sources,(active,expected_sources)
astdb=s.get('astdb_drift') or {}
astdb_families={str(item.get('key','')).split('/')[1] for kind in ('added','removed','updated') for item in astdb.get(kind,[]) if str(item.get('key','')).startswith('/')}
assert astdb_families==expected_astdb,(astdb_families,expected_astdb)
assert not s.get('file_drift') and not s.get('voicemail_drift')
assert s.get('baseline_provenance',{}).get('state')=='trusted'
seen=set()
for table,parts in db.items():
  if table not in expected_sources: continue
  for kind in ('added','removed','updated'):
    for row in parts.get(kind,[]):
      if table=='queues_config':
        changed=set(row.get('fields',{})) if kind=='updated' else set(row)
        seen.update(changed)
      elif table=='queues_details':
        ident=row.get('identity',row)
        if ident.get('keyword'): seen.add(str(ident['keyword']))
        if row.get('keyword'): seen.add(str(row['keyword']))
assert expected_keywords.issubset(seen),(expected_keywords,seen)
PY
    then
      echo "watcher Queue sources=$expected_sources field_names_confirmed"
      return 0
    fi
    attempts=$((attempts + 1))
    sleep 1
  done

  echo 'Queue watcher evidence did not settle to the exact expected sources and AstDB families.' >&2
  compose exec -T custom-watcher python - "$expected_sources" "$expected_keywords" "$expected_astdb" <<'PY'
import json,sys
expected_sources=set(sys.argv[1].split(','))
expected_keywords=set(filter(None,sys.argv[2].split(',')))
expected_astdb=set(filter(None,sys.argv[3].split(',')))
s=json.load(open('/var/lib/pendingchanges-watcher/status.json'))
db=s.get('database_drift',{})
active={name for name,parts in db.items() if any(parts.get(kind) for kind in ('added','removed','updated'))}
astdb=s.get('astdb_drift') or {}
astdb_families={str(item.get('key','')).split('/')[1] for kind in ('added','removed','updated') for item in astdb.get(kind,[]) if str(item.get('key','')).startswith('/')}
print('actual_sources='+','.join(sorted(active))+' expected_sources='+','.join(sorted(expected_sources)))
print('actual_astdb='+','.join(sorted(astdb_families))+' expected_astdb='+','.join(sorted(expected_astdb)))
raise SystemExit(1)
PY
}

run_change() {
  case_suffix=$1; action=$2; group=$3; sources=$4; columns=$5; keywords=$6; page_fields=$7; expected_after=${8:-}; expected_astdb=${9:-}
  case_name="$RUN_TAG-$case_suffix"
  before=$(observed_at)
  "$ROOT_DIR/docker/coverage-discovery" begin "$case_name" >/dev/null
  FREEPBX_LAB_URL="$BASE_URL" FREEPBX_QUEUE_ACTION="$action" FREEPBX_QUEUE_GROUP="$group" \
    python3 "$ROOT_DIR/docker/queue-form-fixture.py"
  wait_newer "$before"
  assert_observation "$sources" "$keywords" "$expected_astdb"
  assert_report "$case_name" "$sources" "$columns" "$expected_astdb"
  FREEPBX_LAB_URL="$BASE_URL" FREEPBX_QUEUE_ACTION=verify-page \
    FREEPBX_QUEUE_EXPECTED_FIELD="$page_fields" FREEPBX_QUEUE_EXPECTED_AFTER="$expected_after" \
    python3 "$ROOT_DIR/docker/queue-form-fixture.py"
  pending=$(compose exec -T custom-watcher python -c 'import json;print(int(json.load(open("/var/lib/pendingchanges-watcher/status.json")).get("need_reload",False)))')
  if [ "$pending" != 1 ]; then
    echo "Queue case $case_suffix did not set Apply Config; stop before baseline changes." >&2
    return 1
  fi
  apply_clean
}

run_change queue-create add-queue create queues_config,queues_details 'extension,descr,id,keyword,data' 'strategy' 'Queue name' 'WhatChanged 4E Synthetic Queue' QPENALTY
run_change queue-name change-queue name queues_config 'descr' 'descr' 'Queue name' 'WhatChanged 4E Synthetic Queue Updated'
run_change queue-members change-queue members queues_details 'id,keyword,data' 'member' 'Static agent member|Restrict dynamic agents' 'PJSIP member 79051' QPENALTY
run_change queue-routing change-queue routing queues_details 'id,keyword,data' 'strategy,timeout,retry,wrapuptime,maxlen,weight' 'Ring strategy|Agent timeout|Retry interval|Wrap-up time|Maximum callers|Queue weight' 'Least Recent'
run_change queue-caller-policy change-queue caller-policy queues_details 'id,keyword,data' 'joinempty,leavewhenempty,announce-position,announce-frequency' 'Join when empty|Leave when empty|Announce caller position|Wait announcement frequency'
run_change queue-failover change-queue failover queues_config 'dest' 'dest' 'Failover destination' 'Extension 79052'
run_change queue-remove remove-queue remove queues_config,queues_details 'extension,descr,id,keyword,data' 'member,strategy' 'Queue name' 'WhatChanged 4E Synthetic Queue Updated' QPENALTY

before=$(observed_at)
FREEPBX_LAB_URL="$BASE_URL" FREEPBX_QUEUE_ACTION=remove-extension python3 "$ROOT_DIR/docker/queue-form-fixture.py"
wait_newer "$before"
pending=$(compose exec -T custom-watcher python -c 'import json;print(int(json.load(open("/var/lib/pendingchanges-watcher/status.json")).get("need_reload",False)))')
if [ "$pending" = 1 ]; then apply_clean; else wait_clean; fi
fixture ensure-absent
wait_clean
echo 'Authenticated Queue lifecycle passed with queue/member fixtures absent and a trusted-clean finish.'
