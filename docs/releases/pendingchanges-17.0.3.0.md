# Pending Changes Tripwire 17.0.3.0

This release substantially expands explicit FreePBX change coverage and turns
the exploratory coverage campaign into repeatable, privacy-safe regression
testing.

We are reasonably confident that WhatChanged now covers the ordinary
configuration surfaces exposed by the enabled official modules in the
canonical FreePBX 17 test installation. Every inventoried area was tested,
explicitly classified, or documented with a safety or availability blocker.
The same unified module also passed compatibility lifecycles on representative
FreePBX 14, 15, and 16 images.

- Add readable, redacted evidence and authenticated lifecycle coverage for
  voicemail settings, call-recording policies, inbound and outbound routes,
  queues, ring groups, Time Groups/Conditions, IVRs, Follow Me, Misc
  Applications/Destinations, Conferences, Callbacks, Announcements, Paging,
  PIN Sets, custom-language metadata, Custom Destinations, Local Calendar
  metadata, System Recordings, User Management, Endpoint Manager mapping,
  Fax concurrent-channel state, Module Admin, and disabled Custom trunks.
- Add a privacy-safe Docker-only discovery harness and finite coverage matrix
  recording tested controls, activation boundaries, exclusions, and blockers
  without exporting configuration values or record identifiers.
- Improve readable labels, secret redaction, fixture ownership checks,
  baseline-provenance handling, coverage-scope migrations, and stabilization
  around delayed FreePBX and AstDB observations.
- Add one fail-closed release-candidate command covering Apache and
  nginx/PHP-FPM FreePBX 17, PHP 5.6/7.4/8.2, and real-image FreePBX 16/15/14
  lifecycles with retained checksummed evidence.

One signed module archive supports FreePBX 14–17 and embeds watcher 0.1.14.
The exact unsigned candidate passed all four deterministic gate legs. The
returned signed set passed checksums, detached OpenPGP signatures, embedded
`module.sig`, exact-candidate identity, and installation through FreePBX Module
Admin.

This is broad evidence, not a universal guarantee. Only explicitly listed
sources and tested controls are claimed. Changes made by unlisted modules,
custom code, future versions, or persistence sources outside the published
coverage matrix may not be detected.
