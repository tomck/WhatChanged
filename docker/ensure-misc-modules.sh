#!/bin/sh
# Install the two official GPL modules needed by the Misc coverage smoke in the disposable lab.
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
export PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin"
compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
changed=0

for module in miscapps miscdests; do
  listing=$(compose exec -T pbx sh -c '/var/lib/asterisk/bin/fwconsole ma list' 2>/dev/null)
  row=$(printf '%s\n' "$listing" | grep -E "\|[[:space:]]*${module}[[:space:]]*\|" || true)
  case "$row" in
    *Enabled*) continue ;;
    *'Not Installed'*|'')
      compose exec -T pbx sh -c "su -s /bin/sh asterisk -c '/var/lib/asterisk/bin/fwconsole ma downloadinstall $module'" >/dev/null
      changed=1
      ;;
    *)
      if [ -n "$row" ]; then
        compose exec -T pbx sh -c "su -s /bin/sh asterisk -c '/var/lib/asterisk/bin/fwconsole ma enable $module'" >/dev/null
        changed=1
      else
        echo "FreePBX Module Admin did not report the official $module module." >&2
        exit 1
      fi
      ;;
  esac
done

if [ "$changed" -eq 1 ]; then
  before=$(compose exec -T custom-watcher python -c \
    'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["observed_at"])')
  compose exec -T custom-watcher python - "$before" <<'PY'
import json
import sys
import time

minimum = float(sys.argv[1])
deadline = time.time() + 180
path = '/var/lib/pendingchanges-watcher/status.json'
while time.time() < deadline:
    try:
        if json.load(open(path)).get('observed_at', 0) > minimum:
            sys.exit(0)
    except (OSError, ValueError):
        pass
    time.sleep(1)
raise SystemExit('Watcher did not complete a post-install observation of the Misc modules.')
PY
  "$ROOT_DIR/docker/apply-freepbx.sh" >/dev/null
  compose exec -T custom-watcher python - <<'PY'
import json
import time
import sys

deadline = time.time() + 180
path = '/var/lib/pendingchanges-watcher/status.json'
while time.time() < deadline:
    try:
        status = json.load(open(path))
        database = status.get('database_drift', {})
        clean = not any(parts.get(kind) for parts in database.values()
                        for kind in ('added', 'removed', 'updated'))
        clean = clean and not any((status.get('astdb_drift') or {}).get(kind)
                                  for kind in ('added', 'removed', 'updated'))
        clean = clean and not status.get('file_drift') and not status.get('voicemail_drift')
        fresh = time.time() - status.get('observed_at', 0) < 120
        trusted = status.get('baseline_provenance', {}).get('state') == 'trusted'
        if fresh and trusted and clean and not status.get('need_reload'):
            print('Official Misc modules installed; lab baseline is trusted and clean.')
            sys.exit(0)
    except (OSError, ValueError):
        pass
    time.sleep(1)
raise SystemExit('Misc module setup did not return to a fresh trusted-clean watcher baseline.')
PY
else
  echo 'Official Misc Applications and Misc Destinations modules are already enabled.'
fi
