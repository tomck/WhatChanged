#!/bin/sh
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
ENV_FILE=${FREEPBX_LAB_ENV_FILE:-"$ROOT_DIR/.env.lab"}
BASE_URL=${FREEPBX_LAB_URL:-http://127.0.0.1:8080}
COMPOSE_FILE="$ROOT_DIR/docker/docker-compose.yml"

if [ ! -r "$ENV_FILE" ]; then
  echo "Missing local lab credentials: $ENV_FILE" >&2
  exit 1
fi

set -a
# shellcheck source=/dev/null
. "$ENV_FILE"
set +a

COOKIE_JAR=$(mktemp)
trap 'rm -f "$COOKIE_JAR"' EXIT HUP INT TERM

INITIAL_PAGE=$(curl -fsS -c "$COOKIE_JAR" -b "$COOKIE_JAR" "$BASE_URL/admin/config.php")
if printf '%s' "$INITIAL_PAGE" | grep -q 'name=.action. value=.setup_admin.'; then
  curl -fsS -o /dev/null -c "$COOKIE_JAR" -b "$COOKIE_JAR" \
    --data-urlencode 'action=setup_admin' \
    --data-urlencode "username=$FREEPBX_LAB_ADMIN_USER" \
    --data-urlencode "password1=$FREEPBX_LAB_ADMIN_PASSWORD" \
    --data-urlencode "password2=$FREEPBX_LAB_ADMIN_PASSWORD" \
    --data-urlencode "email=$FREEPBX_LAB_ADMIN_EMAIL" \
    --data-urlencode 'system_ident=WhatChanged Docker Lab' \
    --data-urlencode 'auto_module_updates=disabled' \
    --data-urlencode 'auto_module_security_updates=emailonly' \
    --data-urlencode 'unsigned_module_emails=disabled' \
    --data-urlencode 'update_every=saturday' \
    --data-urlencode 'update_period=8to12' \
    "$BASE_URL/admin/config.php"
  echo "FreePBX local lab administrator created."
fi

# Ordinary container recreation intentionally preserves the FreePBX database.
# Reconcile the disposable administrator when a developer replaces .env.lab;
# otherwise a 200 response containing the login form can masquerade as a
# successful authenticated fixture run.
case "$FREEPBX_LAB_ADMIN_USER" in
  ''|*[!A-Za-z0-9_.-]*) echo 'Unsafe disposable administrator name.' >&2; exit 2 ;;
esac
password_sha1=$(python3 -c 'import hashlib, os; print(hashlib.sha1(os.environ["FREEPBX_LAB_ADMIN_PASSWORD"].encode()).hexdigest())')
docker compose -f "$COMPOSE_FILE" exec -T database mariadb \
  -uasterisk -plocal-freepbx asterisk \
  -e "UPDATE ampusers SET password_sha1='$password_sha1' WHERE username='$FREEPBX_LAB_ADMIN_USER'"

# Authenticate even on a resumed lab, then complete any module-provided OOBE
# step. A first login can otherwise appear successful while every requested
# module page is replaced by the locale selector.
curl -fsS -L -b "$COOKIE_JAR" -c "$COOKIE_JAR" \
  --data-urlencode "username=$FREEPBX_LAB_ADMIN_USER" \
  --data-urlencode "password=$FREEPBX_LAB_ADMIN_PASSWORD" \
  -o /dev/null "$BASE_URL/admin/config.php"
ADMIN_PAGE=$(curl -fsS -b "$COOKIE_JAR" "$BASE_URL/admin/config.php")
if printf '%s' "$ADMIN_PAGE" | grep -q 'id="localeForm"'; then
  curl -fsS -L -b "$COOKIE_JAR" -c "$COOKIE_JAR" \
    --data-urlencode 'oobeSoundLang=en' \
    --data-urlencode 'oobeGuiLang=en_US' \
    -o /dev/null "$BASE_URL/admin/config.php"
  echo "FreePBX local lab locale setup completed."
fi

FINAL_PAGE=$(curl -fsS -b "$COOKIE_JAR" "$BASE_URL/admin/config.php")
if printf '%s' "$FINAL_PAGE" | grep -q 'name=.action. value=.setup_admin.\|id="localeForm"\|id="loginform"'; then
  echo 'FreePBX local lab setup did not complete.' >&2
  exit 1
fi
echo "FreePBX initial setup is complete."
