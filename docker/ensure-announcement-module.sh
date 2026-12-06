#!/bin/sh
# Ensure the official GPL Announcements module is enabled in the disposable lab.
set -eu
ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
export PATH="$PATH:/Applications/Docker.app/Contents/Resources/bin"
compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
wait_post_install_observation() {
  minimum=$1
  compose exec -T custom-watcher python - "$minimum" <<'PY'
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
raise SystemExit('Watcher did not complete a post-install observation of the Announcements module.')
PY
}
listing=$(compose exec -T pbx fwconsole ma list)
row=$(printf '%s\n' "$listing" | grep -E '\|[[:space:]]*announcement[[:space:]]*\|' || true)
changed=0
case "$row" in
  *Enabled*) echo 'Official GPL Announcements module is already enabled.'; exit 0 ;;
  *'Not Installed'*|'')
    before_install=$(compose exec -T custom-watcher python -c 'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["observed_at"])')
    compose exec -T pbx sh -c "su -s /bin/sh asterisk -c '/var/lib/asterisk/bin/fwconsole ma downloadinstall announcement'" >/dev/null
    changed=1
    ;;
  *)
    if [ -n "$row" ]; then
      before_install=$(compose exec -T custom-watcher python -c 'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["observed_at"])')
      compose exec -T pbx sh -c "su -s /bin/sh asterisk -c '/var/lib/asterisk/bin/fwconsole ma enable announcement'" >/dev/null
      changed=1
    else
      echo 'FreePBX Module Admin did not report the official Announcements module.' >&2
      exit 1
    fi
    ;;
esac
if [ "$changed" -eq 1 ]; then wait_post_install_observation "$before_install"; fi
before=$(compose exec -T custom-watcher python -c 'import json;print(json.load(open("/var/lib/pendingchanges-watcher/status.json"))["observed_at"])')
"$ROOT_DIR/docker/apply-freepbx.sh" >/dev/null
compose exec -T custom-watcher python - "$before" <<'PY'
import json
import sys
import time

minimum = float(sys.argv[1])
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
        fresh = status.get('observed_at', 0) > minimum and time.time() - status.get('observed_at', 0) < 120
        trusted = status.get('baseline_provenance', {}).get('state') == 'trusted'
        if fresh and trusted and clean and not status.get('need_reload'):
            print('Official Announcements module is enabled; post-install lab baseline is trusted and clean.')
            sys.exit(0)
    except (OSError, ValueError):
        pass
    time.sleep(1)
raise SystemExit('Announcements setup did not return to a newer trusted-clean watcher baseline.')
PY
