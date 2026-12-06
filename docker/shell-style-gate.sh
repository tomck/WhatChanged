#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
SHELLCHECK=${SHELLCHECK:-}

if [[ -z "$SHELLCHECK" && -x "$ROOT_DIR/.tools/shellcheck" ]]; then
  SHELLCHECK="$ROOT_DIR/.tools/shellcheck"
elif [[ -z "$SHELLCHECK" ]]; then
  SHELLCHECK=$(command -v shellcheck || true)
fi

if [[ -z "$SHELLCHECK" ]]; then
  echo 'ShellCheck is required for shell-script style validation.' >&2
  echo 'macOS: brew install shellcheck' >&2
  echo 'Debian/Ubuntu: sudo apt-get install shellcheck' >&2
  echo 'RHEL-family: sudo dnf install ShellCheck' >&2
  exit 1
fi

cd "$ROOT_DIR"
scripts=()
while IFS= read -r script; do
  scripts+=("$script")
done < <(find . -type f -name '*.sh' \
  -not -path './.git/*' -not -path './dist/*' -not -path './vendor/*' -not -path './.venv/*' | sort)

if [[ ${#scripts[@]} -eq 0 ]]; then
  echo 'No shell scripts were found for ShellCheck.' >&2
  exit 1
fi

"$SHELLCHECK" --severity=warning -x "${scripts[@]}"

echo 'Shell readability gate passed.'
