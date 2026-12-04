# Coverage discovery roadmap

This roadmap supplies a finite completion rule for the systematic FreePBX
coverage-discovery project. It complements the evidence-only
[coverage matrix](coverage-matrix.md): the matrix says what has been proved;
this ledger says what still needs a terminal classification.

The inventory below is based on the official modules enabled in the canonical
disposable FreePBX 17 lab on 2026-11-29. It is not a claim about every FreePBX
installation, commercial add-on, third-party module, or future module version.

## Completion rule

Discovery is complete for this lab release when:

1. every configuration-changing form area exposed by the enabled official
   modules has one terminal status: **verified**, **blocked**, **out of scope**,
   or **deferred** with a named follow-up;
2. every verified area has an authenticated, owner-guarded regression that
   proves its persistence source, activation boundary, readable evidence,
   privacy behavior, cleanup, and fresh trusted-clean finish;
3. blocked and out-of-scope entries record enough evidence that a future
   contributor will not repeat an unsafe experiment;
4. no area remains **unclassified**;
5. the watcher payload version is bumped for its accumulated behavior changes,
   and the complete Apache, nginx/PHP-FPM, legacy PHP, and real-image release
   gates pass against the exact candidate archive.

This finish line does not imply universal field coverage. A verified row states
only the controls and persistence behavior named in the coverage matrix.

## Relationship to the original six-phase plan

The original plan remains authoritative. The later lettered work was an
implementation detail, not a replacement schedule:

1. establish and document the checkpoint — **complete**;
2. build the privacy-safe discovery harness — **complete**;
3. add structured voicemail coverage — **complete**;
4. create the coverage matrix — **complete**;
5. execute the bounded coverage campaign — **complete** for the canonical lab;
   Phase 5B repaired the high-impact legacy fixtures that could be exercised
   safely, while Fax and unavailable/commercial controls retain explicit
   blockers;
6. run batch and final validation — **pre-candidate validation complete**.
   Focused validation and the complete Apache, nginx/PHP-FPM, legacy PHP, and
   real-image gates pass on the current unversioned tree. The exact candidate
   must be rerun through the same fixed plan after its watcher/module versions
   are chosen.

Phase 5B repaired the Advanced Settings, SIP/PJSIP Settings, outbound-route,
trunk, and Module Admin fixtures named below. Fax maximum channels and absent
commercial modules remain documented blockers rather than unsafe simulations.
The project is now in Phase 6 validation; candidate versioning remains a
separate release decision.

## Terminal statuses already established

### Verified or verified in part

- Core extensions and voicemail; inbound routes; queues; ring groups; call
  recording policy; Follow Me.
- IVR, Time Groups/Conditions, Misc Destinations/Applications, System
  Recordings, Conferences, Callbacks, Announcements, Paging, PIN Sets, custom
  language metadata, and Custom Destinations.
- User Management profile fields, UCP extension assignments, and UCP login
  policy.
- Endpoint Manager behavior is limited to its existing disposable fixture and
  is not a claim of universal module coverage.

## Batch 2 terminal classifications — 2026-11-29

The six high-impact legacy smokes have been reviewed against their fixture
code, watcher assertions, current presenter behavior, and available tests.
Their prior successful release-gate runs are retained as historical evidence;
they are not treated as proof of current page semantics, privacy, or fixture
ownership unless those properties are asserted.

| Area | Terminal status | Evidence and exact remaining condition |
|---|---|---|
| Advanced Settings | **Verified for `RINGTIMER`** | `smoke-breakers.sh` submits `RINGTIMER` through the authenticated handler, requires exact `freepbx_settings` drift and readable live page evidence, applies, restores the captured value, applies again, and finishes fresh/trusted/clean. This does not claim other Advanced Settings fields. |
| SIP/PJSIP Settings | **Verified for Allow Transports Reload** | The replacement fixture reads the real authenticated form, refuses populated secret controls, changes only `allow_reload`, and verifies that only `allow.reload` and `pjsip_allow_reload` mutate. The smoke proves Yes/No semantic output, secret-safe behavior, exact restoration, and a fresh trusted-clean finish. |
| Outbound routes | **Verified for the owned create/update/remove lifecycle** | The fixture refuses collisions and requires an exact route, pattern, sequence, no trunk assignment, and email row before cleanup. Discovery proved `outbound_routes`, `outbound_route_patterns`, `outbound_route_sequence`, and `outbound_route_email`; email values are protected. Current page evidence and trusted-clean restoration passed. No route call was made. |
| Trunks | **Verified for the owned disabled Custom-trunk lifecycle** | The fixture refuses collisions and requires the exact inert Custom target, disabled state, maximum channels, zero patterns, and zero route references. Discovery, protected channel/Caller-ID rendering, current page evidence, exact cleanup, and trusted-clean restoration passed. No call or route used the trunk. |
| Module Admin state | **Verified for the disposable fixture module** | The smoke preserves and restores the fixture's exact presence, version, enabled state, and file tree. The watcher enriches `modules` state with a bounded `module.xml` display name and safely migrates only when prior state still matches; opaque `kvblobstore` cache churn is excluded. Live human-name and Enabled/Disabled evidence passed while `pendingchanges` remained excluded. |
| General Fax settings | **Blocked** | `smoke-fax-settings.sh` exercises `concurrentfax` in `fax_details` through `FreePBX::Fax()->setSettings()` and removes it with direct SQL; it is not an authenticated form lifecycle. The Phase 4R read-only inventory confirmed the enabled GPL Fax form has no maximum-channel control, and its handler rebuilds the declared settings map. Follow-up: identify a supported authenticated Fax field with a safely capturable/restorable value, or retain this form-coverage blocker. `maxrate` is not a substitute for a channel limit. |

## Batch 3 terminal classifications — 2026-11-29

The remaining enabled official modules were inventoried from their installed
FreePBX 17 metadata, entry points, and form handlers. This was a read-only
classification pass: no form was submitted and no job, connection, import,
restore, certificate operation, or runtime feature was invoked.

| Area | Terminal status | Evidence and exact remaining condition |
|---|---|---|
| Backup & Restore | **Deferred** | Backup profiles are persisted in the Backup KVStore and may also create cron schedules, select Filestore targets, send mail, execute pre/post hooks, or run backup/restore operations. The module also maintains volatile job/cache state that is not administrator configuration. Follow-up: design an authenticated metadata-only profile fixture that uses no storage, schedule, notification, hook, transfer, backup, or restore action; explicitly exclude runtime job/cache groups before adding watcher coverage. |
| Bulk Handler | **Out of scope as an independent source** | The page imports and exports configuration for participating modules; it does not define a separate Bulk Handler configuration record. Imported changes must be detected in each destination module's explicitly covered persistence source. Follow-up belongs in roadmap batch 4: test selected import paths only as alternate ingress to already owner-guarded fixtures, never with arbitrary or production data. |
| Certificate Manager | **Deferred** | Its authenticated handlers create/import certificates, CSRs, CAs, private keys, passphrases, filesystem material, renewal cron state, and potentially network-facing Let's Encrypt operations. Reading or persisting key material would violate the product's secret boundary. Follow-up: separately review a metadata-only observer for `certman_certs`/`certman_cas`/`certman_csrs` that never reads certificate bodies, private keys, passphrases, SAN values, or external-service data; do not create a certificate fixture merely to close this inventory. |
| Feature Code Admin | **Deferred** | The form writes shared `featurecodes` rows and requests Apply Config. The table is already an explicit watcher source, but changing an installed module's existing feature code would not be an owner-guarded fixture and current semantic page/privacy behavior is unproved. Follow-up: register a disposable feature code owned by the synthetic lab module, refuse collisions, exercise enable/custom-code/restore through the real form, and remove the fixture exactly. |
| Filestore | **Blocked** | The form manages Local, Email, FTP/SFTP, SSH, S3, and Dropbox targets in the Filestore KVStore and offers live connection tests. Remote drivers contain credentials/tokens; Local targets introduce filesystem ownership and deletion risk. Follow-up: create a separately reviewed Local-only fixture using a unique empty owned directory, with exact KVStore and directory cleanup and no connection test. Remote drivers remain outside the fixture boundary and must never expose secrets. |
| Info Services | **Out of scope as an independent form** | The enabled module has no menu/form entry point. Installation registers Feature Codes and an Advanced Setting for Speaking Clock time format; dialplan generation consumes those shared sources. Those changes belong to Feature Code Admin and Advanced Settings coverage, not a separate Info Services persistence source. No runtime information-service call was made. |

### Blocked or unavailable in the canonical lab

- Parking custom-lot lifecycle: GPL Parking without Parking Pro can only target
  the existing default lot through the observed handler.
- Music on Hold category lifecycle: supported deletion recursively removes the
  category path and does not meet the fixture cleanup boundary.
- Fax maximum channels: the enabled GPL Fax form does not expose that control.
- Generic User Management account disable: no such control was exposed by the
  tested form path.
- Commercial MFA policy: `pbxmfa` is not installed in the disposable lab.
- Commercial or third-party modules not installed in the canonical lab,
  including Endpoint Manager, require a separately prepared disposable fixture
  and are not a blocker for the official-module inventory.

### Runtime/reporting/framework modules

`builtin`, `cdr`, `cel`, `dashboard`, `framework`, `logfiles`, and `pm2` are not
independent Apply Config form-coverage targets. They remain subject to the
general rule that runtime call data, CDR/CEL, sessions, process state, and
framework internals are not configuration evidence sources.

## Remaining bounded batches

The following list replaces open-ended letter phases. Work proceeds in order,
and each batch must end with terminal classifications for all named areas.

1. **Calendar metadata** — verified. The owner-guarded Local metadata lifecycle
   is recorded in the coverage matrix; event/cache groups and remote calendar
   data are excluded from the watcher query.
2. **Existing high-impact smokes** — terminally classified above. Do not rerun
   any blocked lifecycle until its named ownership/restoration condition is
   satisfied. The Advanced Settings regression remains deferred.
3. **Remaining official configuration modules** — terminally classified above.
   Backup & Restore, Certificate Manager, and Feature Code Admin are deferred
   with named safe follow-ups; Filestore is blocked pending a reviewed
   Local-only ownership design. Bulk Handler and Info Services introduce no
   independent configuration source and are out of scope as separate forms.
4. **Alternate ingress and absent-module ledger** — complete. See
   [configuration ingress and absent-module ledger](coverage-ingress-ledger.md).
   It classifies web, CLI, API, import/restore, direct-write, module-management,
   and custom-code paths by their final persistence source and records the
   separate-lab requirement for absent commercial or third-party modules.
5. **Closure audit and release gates** — classification, reconciliation, and
   pre-candidate validation are complete. The four required gate legs now pass
   and are encoded in `docker/release-candidate-gate.sh`, which records a
   durable fail-closed manifest. Choose and bump the watcher/module versions,
   then run that one command again against the exact candidate archive.
   Signing and publication remain separate, explicitly authorized actions.

The module-classification portion of batch 5 is complete in the
[canonical FreePBX 17 module inventory](coverage-module-inventory.md): every
enabled module has a terminal status. The current unversioned tree passed the
complete Apache 17, nginx/PHP-FPM 17, PHP 5.6/7.4/8.2, and digest-pinned real
FreePBX 16/15/14 image gates. The release portion is not complete: the watcher
payload still requires a version bump, followed by one deterministic rerun of
the complete gate against that exact candidate. Versioning, candidate
preparation, signing, and publication remain separate authorized actions.

New field reports after closure become targeted regressions and may expand the
explicit coverage contract. They do not reopen every terminally classified
module or justify a claim that WhatChanged observes everything.
