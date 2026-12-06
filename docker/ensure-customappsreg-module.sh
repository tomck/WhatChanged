#!/bin/sh
# Ensure the official Custom Applications Registry module exists in the
# disposable FreePBX lab through supported Module Admin commands only.
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
export PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin"
compose() { docker compose -f "$COMPOSE_FILE" "$@"; }

listing=$(compose exec -T pbx sh -c '/var/lib/asterisk/bin/fwconsole ma list')
row=$(printf '%s\n' "$listing" | grep -E '\|[[:space:]]*customappsreg[[:space:]]*\|' || true)
changed=0
case "$row" in
  *Enabled*) echo 'Official Custom Applications module is already enabled.'; exit 0 ;;
  *'Not Installed'*|'')
    compose exec -T pbx sh -c "su -s /bin/sh asterisk -c '/var/lib/asterisk/bin/fwconsole ma downloadinstall customappsreg'" >/dev/null
    changed=1
    ;;
  *)
    if [ -n "$row" ]; then
      compose exec -T pbx sh -c "su -s /bin/sh asterisk -c '/var/lib/asterisk/bin/fwconsole ma enable customappsreg'" >/dev/null
      changed=1
    else
      echo 'FreePBX Module Admin did not report the official customappsreg module.' >&2
      exit 1
    fi
    ;;
esac

if [ "$changed" -eq 1 ]; then
  before=$(compose exec -T custom-watcher python -c \
    'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["observed_at"])')
  compose exec -T custom-watcher python - "$before" <<'PY'
import json,sys,time
path='/var/lib/pendingchanges-watcher/status.json'; minimum=float(sys.argv[1])
for _ in range(180):
 s=json.load(open(path))
 if s.get('observed_at',0)>minimum: sys.exit(0)
 time.sleep(1)
raise SystemExit('Watcher did not complete a post-install observation of the Custom Applications module.')
PY
  "$ROOT_DIR/docker/apply-freepbx.sh" >/dev/null
  compose exec -T custom-watcher python - <<'PY'
import json
import time
import sys

path = '/var/lib/pendingchanges-watcher/status.json'
before = json.load(open(path)).get('observed_at', 0)
previous = before
count = 0
for _ in range(240):
    status = json.load(open(path))
    database = status.get('database_drift', {})
    dirty = any(parts.get(kind) for parts in database.values()
                for kind in ('added', 'removed', 'updated'))
    dirty = dirty or any((status.get('astdb_drift') or {}).get(kind)
                         for kind in ('added', 'removed', 'updated'))
    dirty = dirty or bool(status.get('file_drift')) or bool(status.get('voicemail_drift'))
    if (status.get('observed_at', 0) > previous
            and time.time() - status.get('observed_at', 0) < 120
            and status.get('baseline_provenance', {}).get('state') == 'trusted'
            and not status.get('need_reload') and not dirty):
        previous = status['observed_at']
        count += 1
        if count == 2:
            print('Official Custom Applications module is installed; disposable-lab baseline is trusted and clean.')
            sys.exit(0)
    time.sleep(1)
raise SystemExit('Custom Applications module setup did not return to two newer trusted-clean observations.')
PY
fi
