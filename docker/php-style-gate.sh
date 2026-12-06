#!/usr/bin/env bash
set -euo pipefail

root_dir=$(cd "$(dirname "$0")/.." && pwd)
cd "$root_dir"

if ! command -v composer >/dev/null 2>&1; then
  echo 'Composer is required for the PHP coding-style gate.' >&2
  echo 'Install Composer, then run: composer install --no-interaction --no-progress' >&2
  exit 1
fi

if [[ ! -f composer.lock ]]; then
  echo 'composer.lock is missing; refusing an unpinned PHP_CodeSniffer run.' >&2
  echo 'Run: composer update --no-interaction --no-progress' >&2
  exit 1
fi

if [[ ! -x vendor/bin/phpcs ]]; then
  echo 'PHP_CodeSniffer is not installed for this checkout.' >&2
  echo 'Run: composer install --no-interaction --no-progress' >&2
  exit 1
fi

composer validate --no-check-publish --no-interaction
composer lint:style

echo 'PHP PSR-12 coding-style gate passed'
