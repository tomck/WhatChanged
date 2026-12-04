# Configuration ingress and absent-module ledger

WhatChanged observes explicitly configured persistence sources, not every path
that can write them. A supported GUI, CLI, API, import, restore, or custom tool
may therefore be visible when it reaches a listed database table, AstDB family,
or file, but the ingress itself does not create universal coverage.

This ledger is a classification document, not a claim that every path below
has been exercised. The tested field-level evidence remains in the
[coverage matrix](coverage-matrix.md).

## Ingress classifications

| Ingress | Detection boundary | Attribution boundary | Status |
|---|---|---|---|
| Authenticated FreePBX web form | State changes are visible only when the form writes an explicitly observed source. The coverage matrix identifies handlers actually exercised in the disposable lab | The request sensor may correlate account, time, page/module/action, method, and success. This is evidence of who may have staged work, never proof of causation | **Covered only for tested forms and fields** |
| `fwconsole` or another local CLI | A write to an explicitly observed table, AstDB family, generated Asterisk file, or module marker can be detected. Unlisted state remains invisible | A local CLI invocation does not pass through the authenticated web request sensor; the page must say the origin is unavailable rather than infer a GUI administrator | **Source-dependent; origin unavailable** |
| Module-provided API, GraphQL, or remote automation | Detection depends on the final persistence source, not the API name. A module may bypass the same handler or write additional state | API identity is not administrator web-request evidence unless a separately reviewed sensor records only approved metadata. Tokens, request bodies, and session identifiers must never be captured | **Source-dependent; not generally attributed** |
| Bulk Handler import | The module is an alternate ingress to destination-module configuration and has no independent configuration source. Each destination source must be explicitly covered | Import-file contents and values are outside the feedback/sensor boundary | **Out of scope as an independent source; selected destination fixtures deferred** |
| Backup restore or migration | A restore can replace many database, KVStore, AstDB, and filesystem sources at once. Listed sources may show drift, but completeness cannot be inferred | Restore contents, credentials, archives, and job data are not attribution evidence and must not be ingested by the watcher | **Not a universal coverage path** |
| Direct SQL or AstDB write | Detected only for an explicitly listed table/family and only after the watcher observes the completed state | No authenticated administrator request exists; origin is unavailable | **Source-dependent; origin unavailable** |
| Direct Asterisk configuration-file edit | Files under the explicit generated-file boundary may produce file drift. `voicemail.conf` has additional structured mailbox parsing; other files may remain path-level evidence | File edits are not attributable to a FreePBX administrator request, and a direct edit may not set FreePBX's reload flag | **Path-level unless explicitly parsed** |
| Module install, upgrade, enable, or disable | The `modules` row and module release markers are explicit observer sources, except the observer's own module-owned state. The existing lifecycle smoke is blocked pending exact fixture restoration and current page/privacy assertions | GUI requests may be correlated; CLI module actions have no web attribution | **Watcher-level evidence exists; semantic regression blocked** |
| Third-party or custom code | Only writes that land in explicitly listed sources can be observed. Custom tables, AstDB families, files, caches, services, or immediate side effects are not discovered automatically | Attribution depends on the supported request sensor and remains inferential | **Unlisted sources are not covered** |

## Absent-module ledger for the canonical lab

The canonical disposable FreePBX 17 lab does not activate or simulate
commercial entitlements merely to close coverage. These areas require a
separately prepared disposable fixture and their absence does not block the
official enabled-module inventory:

- Endpoint Manager: prior disposable-fixture evidence is narrow and does not
  establish full Endpoint Manager coverage.
- `pbxmfa`: not installed; no authenticator, trusted-device, or MFA policy data
  was inspected.
- Parking Pro: not installed; GPL Parking cannot safely create an owned custom
  lot through the observed handler.
- Other commercial Sangoma modules and third-party modules not present in the
  installed module inventory.

No production PBX may be used to fill these gaps. A future fixture must be
disposable, licensed legitimately, owner-guarded, privacy-reviewed, and
limited to the controls named in its evidence row.

## Consequence for operators

When Apply Config is pending but no listed source changed, WhatChanged must
continue to say `Reload requested; origin unavailable.` It must not turn the
absence of observed evidence into a clean bill of health or a claim that the
reload flag is spurious.
