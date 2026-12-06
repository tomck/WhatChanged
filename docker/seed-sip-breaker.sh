#!/bin/sh
# Compatibility wrapper for the ownership-preserving SIP Settings fixture.
set -eu

ROOT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
exec python3 "$ROOT_DIR/docker/sip-settings-form-fixture.py" "$@"
