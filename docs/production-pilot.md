# Production pilot runbook

This runbook is for a single noncritical FreePBX 17 PBX after the Docker smoke
suite has passed. It does not authorize a production configuration change.
The watcher and module are observers: they must not call Apply Changes,
restart Asterisk, or modify FreePBX configuration.

## Authenticated request attribution

The watcher installs request attribution by default. It is intentionally much
smaller than a general web audit logger: successful authenticated FreePBX
write requests append only the account name, timestamp, page/module/action,
method, and status to a bounded local JSONL file. Form values, cookies,
sessions, headers, and credentials are never recorded. There is no additional
full database scan for attribution itself: the watcher uses a lightweight
five-second reload/event probe and performs its bounded full observation on a
transition, an event, or at most once every 30 seconds while idle.
The separate module-file tree digest runs every five minutes and is pulled
forward when authenticated request metadata indicates Module Admin activity.

Treat **likely staged by** and **possible actors** as investigative leads, not
proof. A shared or stolen account, concurrent admins, CLI, API, automation,
direct database change, or custom PHP path can defeat exact attribution. The
state diff remains the authoritative evidence of what the bounded watcher saw.

## Release preparation

1. Start from a reviewed, tagged Git revision, run `scripts/package-module.sh`,
   and run `./docker/validate-module-archive.sh dist/pendingchanges-<version>.tgz`.
2. Optionally use FreePBX local signing on the target PBX to add tamper
   evidence. It is PBX-specific and is not required for functional validation.
   Do not copy the Docker lab's PHP compatibility shim or any lab credentials
   to the PBX.
3. Validate the archive in a fresh disposable Docker volume using Module Admin
   before placing it on a PBX.

## Pilot prerequisites

- A current backup and a maintenance/change record exist for the pilot.
- The watcher has a dedicated MariaDB account limited to `SELECT` on the
  FreePBX configuration database. It must not have write, DDL, or reload
  permissions. It follows FreePBX's configured `AMPDBSOCK` for a local socket,
  or `AMPDBHOST` and `AMPDBPORT` for TCP.
- FreePBX's configured `ASTETCDIR`, `AMPWEBROOT/admin/modules`, and (when enabled)
  `ASTVARLIBDIR/astdb.sqlite3` are mounted/readable
  read-only by the watcher. Its state directory is writable only by its own
  service account.
- The module uses the same status document read-only. Keep it unavailable if
  its permissions cannot be made safe.
- The watcher uses an explicit FreePBX configuration-table allowlist and a
  5,000-row cap per watched table. It never reads CDR, CEL, queue-log, or
  unknown add-on tables. A table above the cap is displayed as a coverage
  limitation, not as a pending change; review that notice before relying on
  the report as complete.

## Installation and validation

1. Copy the reviewed archive to the pilot PBX, install it through Module Admin,
   and start the watcher service. Confirm Module Admin lists it as either
   signed or explicitly **Unsigned** (the expected status for an intentionally
   unsigned local archive); do not mistake the warning for an install failure.
   On the Reports page require **Healthy**, **Current full watcher snapshot**,
   and (for administrator correlation) **Loaded for this FreePBX web request**.
   A running unit without a recent completed observation is not healthy.
2. Perform a known, normal Apply Changes. Wait for the watcher to record a
   clean baseline; retain only that baseline and its current status document.
   Require the page to report **Baseline: Continuity verified**. If continuity
   is uncertain after watcher downtime, perform a reviewed Apply Config before
   treating subsequent comparisons as authoritative.
3. Make one documented, reversible test change without Apply Changes. Verify
   the page/CLI reports the correct added, updated, or removed record.
4. Revert or apply that test change through the normal FreePBX workflow. Verify
   the next clean baseline has no remaining drift.
5. Make no automatic remediation based on the report. Treat it as a review
   signal and compare it with the change record before an operator applies
   unrelated pending changes.

## Redaction key lifecycle

Secret-looking values are never persisted in cleartext. Before persistence
they are replaced with an installation-keyed `HMAC-SHA256` fingerprint
(`[protected hmac-sha256:…]`); the public report shows only `[redacted]`.
The watcher key lives at `$ASTVARLIB/pendingchanges-watcher/redaction.key`, owned by the
Asterisk service account with mode `0600`. It is created automatically on the
first baseline snapshot; no manual step is needed on install.

- Check it with `sudo -u asterisk /var/lib/asterisk/bin/pendingchanges doctor`
  (`redaction_key_state`, `redaction_key_path`, `redaction_key_detail`,
  `redaction_key_remedy`). `ok` and `absent` (pre-first-snapshot) are normal.
  `invalid` or `unreadable` fails doctor (exit 2); `insecure` (group/other
  readable — fix with `chmod 0600` as root) warns.
- Require `coverage_regressed=no`. The doctor exits 2 if a table that was
  readable in the applied baseline is no longer visible, lists it in
  `coverage_regressed_tables`, and prints the exact embedded installer command
  in `coverage_regression_remedy`. Restore installer-managed grants or, when a
  legitimate reviewed Apply Config is already appropriate, let that applied
  state establish a new baseline. A still-unavailable table then becomes an
  optional visibility limitation rather than an all-clear claim.
- **Loss is not exposure.** Fingerprints are one-way; a lost key reveals no
  secrets. It does break comparability: every protected field will report as
  changed against the new key. Rotate deliberately only after confirming that
  FreePBX has no pending Apply Config: stop the watcher, preserve a timestamped
  root-only copy of the complete watcher state directory, move
  `redaction.key`, `baseline.json`, `runtime.json`, and `status.json` into that
  copy, then start the watcher. It creates a new key and clean baseline on its
  next completed observation. If a reload is pending it refuses to invent that
  baseline. Never delete the key merely to silence drift.
- **Backups containing the key are sensitive.** Anyone holding the key plus a
  baseline can test guesses against fingerprints offline (slow, but possible).
  Encrypt pilot backups and restrict who can read them.

## Backup, restore, and reinstall

- The Framework-side baseline lives in module kvstore and rides a FreePBX
  module backup when the module is included. The watcher state directory
  (`pendingchanges-watcher/`: `baseline.json`, `runtime.json`, `status.json`,
  `feedback.jsonl`), the attribution log, the watcher environment file, and
  the redaction key are **outside** FreePBX Backup. Either back up
  `/var/lib/asterisk/pendingchanges-*` and the key alongside the PBX backup,
  or plan to re-seed after restore.
- After a restore, run `doctor` and require the same three signals as a fresh
  install (Healthy, current snapshot, verified continuity). A restored
  baseline without its original redaction key is not comparable: perform a
  reviewed Apply Config and seed fresh rather than trusting the old
  comparison.
- Run the module's `bin/uninstall-watcher` before uninstalling the module. It
  removes watcher executables, the service, and the web-PHP sensor while
  deliberately retaining the environment, evidence, redaction key, and
  SELECT-only database account so a final report survives removal. Remove the
  retained material separately only under local retention policy.

## Rollback

Stop the watcher and remove the module through Module Admin. Preserve the
final status document and baseline only if local retention policy permits.
This rollback changes neither generated Asterisk configuration nor PBX call
handling.

## Scope statement

Treat a clean report as “no drift detected in the named coverage,” never as
proof that no PBX state changed. The watcher reads only its explicit database
table allowlist, generated Asterisk files, module release markers, and these
explicit AstDB families: `AMPUSER`, `DEVICE`, `CF`, `CFB`, `CFU`, `CFNA`,
`DND`, `CW`, `FOLLOWME`, `BLKVM`, and `QPENALTY`. Other AstDB data, arbitrary custom
modules, and runtime state are out of scope unless deliberately added and
smoke-tested.

The database allowlist includes FreePBX's `modules` activation records, so an
enable or disable operation is reported by module name. Module file digests
remain a separate signal for installed code changes; cached module-signature
verification metadata is not treated as pending configuration.
The observer's own `pendingchanges` module record is excluded as module-owned
state; other module enable/disable/version records remain covered.

User Management coverage includes the bounded `userman_users` and
`userman_users_settings` tables. This includes profile fields such as email
and timezone, plus per-user UCP settings. The settings table is joined to the
username for a readable local report; secret-looking values are redacted, and
the public feedback export retains only source/count/field-name metadata.

System Recordings coverage includes the `recordings` metadata table, so added,
renamed, updated, and deleted recording definitions are observable. The
watcher does not ingest audio content. Replacing an audio file outside the
normal FreePBX workflow without changing its database metadata may therefore
appear only as generated/out-of-band file drift or remain outside coverage.

Extension call-recording policy stored below the `AMPUSER` AstDB family is
covered, including the external-call recording key used by the extension
form. This observes the staged policy value; it does not inspect call audio.

When the commercial MFA module is installed, durable policy and authenticator
configuration in `pbxmfa_auth_via_all` and `pbxmfa_auth_via_app` is covered.
Authenticator secrets are always redacted. OTP delivery, backup codes,
trusted-device/session state, and other runtime MFA tables are deliberately
excluded because they are authentication activity rather than staged PBX
configuration.

Fax Configuration coverage includes the bounded `fax_details` settings table,
including the concurrent fax channel limit. Fax store/history records are not
configuration evidence and remain outside the allowlist.

If the health card reports delayed, stale, invalid, unreadable, unconfigured,
or not installed, the full watcher result is not current. The module may show
last-known or framework-only evidence to aid diagnosis, but it deliberately
refuses to describe an empty degraded result as clean.
