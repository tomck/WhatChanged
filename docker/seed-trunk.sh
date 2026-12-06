#!/bin/sh
# Create, edit, or remove a harmless Custom trunk using FreePBX's real,
# authenticated form handler.  It is for the disposable Docker lab only:
# no route references it and its Dial string intentionally cannot reach a
# carrier.
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"
ENV_FILE=${FREEPBX_LAB_ENV_FILE:-"$ROOT_DIR/.env.lab"}
BASE_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:8080}
ACTION=${FREEPBX_TRUNK_ACTION:-seed}
BASE_NAME='WhatChanged Lab Custom Trunk'
UPDATED_NAME='WhatChanged Lab Custom Trunk Updated'
BASE_DB_NAME='WhatChanged_Lab_Custom_Trunk'
UPDATED_DB_NAME='WhatChanged_Lab_Custom_Trunk_Updated'
DIAL_STRING='Local/invalid@from-internal/$OUTNUM$'

case "$ACTION" in seed|update|cleanup) ;; *) exit 2 ;; esac
[ -r "$ENV_FILE" ] || exit 2
case "$BASE_URL" in http://127.0.0.1:*|http://localhost:*) ;; *) exit 2 ;; esac
set -a
# shellcheck source=/dev/null
. "$ENV_FILE"
set +a

COOKIE_JAR=$(mktemp)
TRUNK_PAGE=$(mktemp)
trap 'rm -f "$COOKIE_JAR" "$TRUNK_PAGE"' EXIT HUP INT TERM
curl -fsS -c "$COOKIE_JAR" "$BASE_URL/admin/config.php" >/dev/null
curl -fsS -L -b "$COOKIE_JAR" -c "$COOKIE_JAR" \
  --data-urlencode "username=$FREEPBX_LAB_ADMIN_USER" \
  --data-urlencode "password=$FREEPBX_LAB_ADMIN_PASSWORD" \
  -o /dev/null "$BASE_URL/admin/config.php"

refresh() { curl -fsS -b "$COOKIE_JAR" -o "$TRUNK_PAGE" "$BASE_URL/admin/config.php?display=trunks"; }
compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
ids() {
  awk -v base="$BASE_NAME" -v updated="$UPDATED_NAME" '
    BEGIN { RS="</tr>" }
    # FreePBX normalizes spaces in a trunk name to underscores on save.
    index($0, base) || index($0, updated) ||
    index($0, "WhatChanged_Lab_Custom_Trunk") {
      if (match($0, /OUT_[0-9]+/)) { v=substr($0,RSTART,RLENGTH); gsub(/[^0-9]/,"",v); print v }
    }' "$TRUNK_PAGE" | sort -u
}
prove_owned() {
  id=$1
  expected_name=$2
  case "$id" in ''|*[!0-9]*) echo 'Refusing non-numeric trunk fixture id.' >&2; return 1 ;; esac
  result=$(compose exec -T database mariadb -uasterisk -plocal-freepbx asterisk -N -e "
SELECT IF(
  (SELECT COUNT(*) FROM trunks WHERE trunkid=$id)=1
  AND (SELECT COUNT(*) FROM trunks WHERE trunkid=$id AND tech='custom'
       AND channelid='Local/invalid@from-internal/\$OUTNUM\$'
       AND name='$expected_name' AND disabled='on' AND maxchans='1')=1
  AND (SELECT COUNT(*) FROM trunk_dialpatterns WHERE trunkid=$id)=0
  AND (SELECT COUNT(*) FROM outbound_route_trunks WHERE trunk_id=$id)=0,
  'owned', 'collision'
);" | tail -1)
  [ "$result" = owned ] || {
    echo "Refusing trunk action: trunk $id does not exactly match the disabled owned fixture." >&2
    return 1
  }
}
remove() {
  refresh; found=$(ids)
  [ -z "$found" ] && return 0
  [ "$(printf '%s\n' "$found" | sed '/^$/d' | wc -l | tr -d ' ')" = 1 ] || {
    echo 'Refusing cleanup: more than one trunk uses the fixture names.' >&2; return 1;
  }
  id=$found
  db_name=$(compose exec -T database mariadb -uasterisk -plocal-freepbx asterisk -N -e \
    "SELECT name FROM trunks WHERE trunkid=$id;" | tail -1)
  case "$db_name" in
    "$BASE_DB_NAME") prove_owned "$id" "$BASE_DB_NAME" ;;
    "$UPDATED_DB_NAME") prove_owned "$id" "$UPDATED_DB_NAME" ;;
    *) echo 'Refusing cleanup: the trunk name is not owned by this fixture.' >&2; return 1 ;;
  esac
  curl -fsS -L -b "$COOKIE_JAR" --referer "$BASE_URL/admin/config.php?display=trunks&extdisplay=OUT_$id" \
    --data-urlencode 'display=trunks' --data-urlencode 'action=deltrunk' \
    --data-urlencode "extdisplay=OUT_$id" -o /dev/null "$BASE_URL/admin/config.php"
}
post() {
  action=$1; id=$2; name=$3; dial=$4
  curl -fsS -L -b "$COOKIE_JAR" --referer "$BASE_URL/admin/config.php?display=trunks&tech=custom" \
    --data-urlencode 'display=trunks' --data-urlencode "action=$action" \
    --data-urlencode 'tech=custom' --data-urlencode "extdisplay=$id" \
    --data-urlencode "trunk_name=$name" --data-urlencode "channelid=$dial" \
    --data-urlencode 'usercontext=notneeded' --data-urlencode 'outcid=' \
    --data-urlencode 'maxchans=1' --data-urlencode 'dialoutprefix=' \
    --data-urlencode 'keepcid=off' --data-urlencode 'disabletrunk=on' \
    --data-urlencode 'continue=off' --data-urlencode 'dialopts=' \
    --data-urlencode 'bulk_patterns=' -o /dev/null "$BASE_URL/admin/config.php"
}

case "$ACTION" in
  cleanup) remove; echo 'Removed disposable custom-trunk fixture' ;;
  seed)
    refresh; found=$(ids)
    [ -z "$found" ] || { echo 'Refusing creation: a trunk already uses a fixture name.' >&2; exit 1; }
    # Invalid by design as a dial target; the disabled trunk is never routed.
    post addtrunk '' "$BASE_NAME" "$DIAL_STRING"
    refresh; found=$(ids); [ "$(printf '%s\n' "$found" | sed '/^$/d' | wc -l | tr -d ' ')" = 1 ] || exit 1
    prove_owned "$found" "$BASE_DB_NAME"
    echo "Staged disposable custom trunk $found"
    ;;
  update)
    refresh; found=$(ids); [ "$(printf '%s\n' "$found" | sed '/^$/d' | wc -l | tr -d ' ')" = 1 ] || exit 1
    prove_owned "$found" "$BASE_DB_NAME"
    # Keep the composite trunk identity intact: changing a Custom dial string
    # changes the Core table's natural key and is therefore correctly shown as
    # remove/add.  This fixture is specifically the editable-name path.
    post edittrunk "OUT_$found" "$UPDATED_NAME" "$DIAL_STRING"
    refresh; updated=$(ids); [ "$updated" = "$found" ] || {
      echo 'Trunk fixture identity changed unexpectedly during update.' >&2; exit 1;
    }
    prove_owned "$found" "$UPDATED_DB_NAME"
    echo "Staged disposable custom trunk $found update"
    ;;
esac
