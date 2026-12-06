# Contributing

Thank you for helping improve WhatChanged. The project accepts coverage fixes,
compatibility reports, tests, documentation, and carefully bounded support for
additional FreePBX state stores.

## Safety contract

- Develop and test only in the disposable Docker labs. Never submit production
  PBX data, credentials, extensions, trunks, call records, or configuration
  archives.
- Keep the module and watcher read-only. They must never Apply Config, reload
  Asterisk, or automatically revert a setting.
- Add new sources to the explicit Coverage contract, bound their size, redact
  secret-looking fields, and include a fixture proving add/update/remove
  behavior plus a clean post-apply baseline.
- Preserve PHP 5.6 syntax for FreePBX 14/15 and Python 3.6 syntax for the
  portable watcher unless the compatibility policy is deliberately raised.
- Use synthetic identifiers in tests and bug reports. A clean report must never
  be advertised as universal detection.

## FreePBX 17 Docker lab

Copy the example environment file and set test-only credentials:

```sh
cp .env.lab.example .env.lab
docker compose -f docker/docker-compose.yml up --build
./docker/bootstrap-freepbx.sh
```

The lab uses Debian 12, FreePBX 17, project-scoped Docker volumes, MariaDB, the
watcher, and synthetic fixtures. Never point its mounts or environment values
at a production PBX. Ordinary restarts preserve the lab volumes; use the
documented reset only when a genuinely fresh environment is required.

Before preparing a release candidate, run every required gate with one
fail-closed command:

```sh
composer install --no-interaction --no-progress
./docker/release-candidate-gate.sh
```

It first enforces the pinned PSR-12 PHP_CodeSniffer ruleset, then runs the
Apache FreePBX 17, nginx/PHP-FPM FreePBX 17, legacy PHP, and
digest-pinned FreePBX 16/15/14 real-image gates in a fixed order. Each run
leaves per-leg logs, source and artifact SHA-256 identities, and a durable
summary beneath ignored `dist/release-gates/`. Use `--list` to inspect the
plan or `--check-plan` to verify that none of the required legs is missing.
Passing this unsigned-candidate command does not replace validation of the
exact returned signed archive through Module Admin.

Run the complete FreePBX 17 release gate with:

```sh
./docker/lab-gate.sh
```

Run the identical gate through nginx and PHP-FPM, with assertions that Apache
is stopped and does not serve the GUI, with:

```sh
./docker/nginx-lab-gate.sh
```

The nginx fixture listens on `127.0.0.1:8081` under a separate Compose project,
so it can coexist with the ordinary Apache fixture without sharing PBX state.
The image still contains the Apache package because FreePBX's upstream Debian
installer requires it; the nginx gate proves that no Apache process is active.

That single command covers packaging and Module Admin installation, watcher
unit tests, request-audit behavior, embedded Debian/portable layouts,
authenticated extension/ring-group/queue fixtures, create/update/delete drift,
SIP and Advanced Settings breakers, AstDB immediate state, module disable,
User Management/UCP, fax channels, outbound routes, disabled custom trunks,
Apply Config baseline refreshes, and final watcher-health rendering.

Useful focused scenarios include:

```sh
./docker/smoke-freepbx-http.sh
./docker/smoke-breakers.sh
./docker/smoke-astdb-secret-baseline.sh
./docker/smoke-outbound-route.sh
./docker/smoke-trunk.sh
./docker/smoke-embedded-watcher.sh
./docker/smoke-watcher-health-page.sh
```

Each fixture owns a synthetic namespace and must remove only its own data. A
scenario is not complete until Apply Config has succeeded and the watcher has
returned to a clean current baseline.

Stop the ordinary lab without deleting volumes:

```sh
docker compose -f docker/docker-compose.yml down
```

The repository's FreePBX image is a test fixture, not a supported production
PBX distribution.

## FreePBX 14–16 compatibility

There is one module source tree and one archive for FreePBX 14–17. Run the
cross-version syntax, metadata, page-rendering, request-sensor, and embedded
payload checks with:

```sh
./docker/legacy-compatibility-gate.sh
```

Then run the digest-pinned real-image lifecycle probes:

```sh
./docker/legacy-real-image-gate.sh
```

The current fixtures exercise PHP 5.6, 7.4, and 8.2 plus representative
FreePBX 14, 15, 16, and 17 installations. They are compatibility probes, not
claims that those historical platforms are secure or officially supported.
See [the legacy Docker guide](docs/legacy-docker-lab.md) and
[test matrix](docs/legacy-test-matrix.md) for the exact image digests and proof
boundary.

## Watcher architecture

`docker/custom-watcher/watcher.py` is the canonical watcher implementation.
The module packaging program embeds that source with the service, environment,
database configurator, and web-PHP request sensor. The root installer chooses
an operating-system filesystem layout; Module Admin never performs those
privileged changes implicitly.

The lightweight probe checks reload and request-event transitions every five
seconds. A bounded full state scan runs on a transition/event and at most every
30 seconds while idle. The heavier module-tree scan runs every five minutes or
after observed Module Admin work.

The web-PHP sensor records only authenticated username, timestamp, page/module
action, method, and HTTP status for successful administrative writes. It must
never record form values, headers, cookies, sessions, or credentials.

## Build and package

The PHP module uses a PSR-4 namespace layout and is formatted against the
project's PSR-12 ruleset. After installing development dependencies, check it
with:

```sh
composer install
composer lint:style
```

The ruleset documents two compatibility exceptions: PHP 5.6 cannot express
constant visibility, and FreePBX's conventional BMO entry point must register
the module autoloader while declaring the framework class.

Python development tools are pinned separately from the runtime watcher. Set up
the repository-local environment and run the offline readability gate with:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
./docker/python-style-gate.sh
```

Shell scripts are checked without executing them. Install ShellCheck with the
host package manager, then run:

```sh
./docker/shell-style-gate.sh
```

These checks do not start Docker or submit FreePBX forms. The Python gate also
enforces the fixture command-dispatch limit so future action lists do not grow
back into long `if`/`elif` ladders. The current complexity ceiling is 20; reduce
complex code by extracting named decisions and operations rather than adding a
suppression.

Build the unified module and both optional standalone watcher formats with:

```sh
./scripts/package-module.sh
./scripts/package-watcher.sh
./scripts/package-watcher-portable.sh
```

Generated archives belong in `dist/` and on GitHub Releases, not in source
history. Validate the Module Admin archive in the disposable lab:

```sh
./docker/validate-module-archive.sh \
  dist/pendingchanges-17.0.2.2.tgz
```

The standalone watcher packages are optional for users because the module now
contains the canonical payload. They remain release artifacts for operators
who prefer operating-system package management.

## Signing and releases

Never copy a private key into the repository or Docker lab. Assemble the
unsigned transfer bundle with:

```sh
./scripts/package-release-signing-bundle.sh
```

Sign that bundle interactively on the approved FreePBX signing host, retrieve
its `signed/` directory, and verify every checksum, detached signature, and
embedded `module.sig` before publication:

```sh
./scripts/verify-github-release-set.sh dist/signed-release
```

The full tag, signing-host, and guarded publishing workflow is documented in
[the GitHub release runbook](docs/github-releases.md). The tag must identify the
reviewed source commit used to build the signed module.

## Codex-assisted commits

This repository keeps AI attribution in Git instead of relying on a client
setting. Codex contributors use `scripts/codex-commit.sh`. If the optional
user-level `ai-commit` detector is installed (`~/.ai-tools/ai-commit`, or the
path in `AI_TOOLS_COMMIT`), the script delegates to it, and the detector reads
the active harness's own session record instead of asking an agent to type or
remember its model:

```sh
./scripts/codex-commit.sh -- -m "Describe the change"
```

The detector exits with status 3 if it cannot determine the model and reasoning
effort with certainty. In that case, ask the user for the exact values; never
guess or reuse values from an earlier turn.

The detector is not part of this repository and you do not need it. Without it,
`scripts/codex-commit.sh` falls back to `scripts/ai-commit.sh`, so supply the
values yourself after enabling the hook (see below):

```sh
./scripts/codex-commit.sh --agent Codex --model MODEL --effort LEVEL \
  -- -m "Describe the change"
```

The versioned hook remains available for other project-integrated agents.
Enable it once per checkout before using those wrappers:

```sh
./scripts/install-git-hooks.sh
./scripts/claude-commit.sh --model claude-sonnet-5-5 --effort high \
  -- -m "Describe the change"
```

Other agents use `./scripts/ai-commit.sh --agent NAME --model MODEL --effort LEVEL ...`.
The commit receives `Assisted-by: AGENT:MODEL` and, when known,
`Agent-Version` and `Reasoning-Effort` trailers (`claude-commit.sh` detects the
Claude Code version itself). An `Agent-Thread` trailer is written only when you
pass `--thread ID` explicitly (`--with-thread` on the optional detector); it
identifies a conversation at the AI provider, so it is off by default. A missing identity
is refused rather than guessed. Ordinary human-created `git commit` remains
untouched. Run
`./scripts/test-git-attribution.sh` to test the hook without creating a
commit.
