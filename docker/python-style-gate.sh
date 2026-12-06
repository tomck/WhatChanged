#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
RUFF=${RUFF:-}

if [[ -z "$RUFF" && -x "$ROOT_DIR/.venv/bin/ruff" ]]; then
  RUFF="$ROOT_DIR/.venv/bin/ruff"
elif [[ -z "$RUFF" ]]; then
  RUFF=$(command -v ruff || true)
fi

if [[ -z "$RUFF" ]]; then
  echo 'Ruff is required for Python style validation.' >&2
  echo 'Run: python3 -m venv .venv && .venv/bin/python -m pip install -r requirements-dev.txt' >&2
  exit 1
fi

cd "$ROOT_DIR"
"$RUFF" check docker scripts
python3 docker/test-fixture-dispatch-style.py

echo 'Python readability gate passed.'
