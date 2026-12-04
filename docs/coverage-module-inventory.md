# Canonical FreePBX 17 module inventory

This is the closure inventory for the official modules enabled in the
canonical disposable FreePBX 17 lab on 2026-11-29. Each module has a terminal
classification. **Verified** always means only the controls named in the
[coverage matrix](coverage-matrix.md), never every field or every possible
version of the module.

| Module | Installed version | Terminal status | Scope or reason |
|---|---:|---|---|
| announcement | 17.0.2.1 | **Verified** | Scoped authenticated Announcement lifecycle in the matrix |
| backup | 17.0.12 | **Deferred** | Metadata-only profile fixture required; job/cache, storage, hooks, schedules, backup, and restore actions excluded |
| builtin | — | **Out of scope** | Framework-provided pseudo-module, not an independent configuration form |
| bulkhandler | 17.0.7.1 | **Out of scope** | Alternate ingress to destination-module persistence; see ingress ledger |
| calendar | 17.0.4.24 | **Verified** | Local calendar metadata only; events, caches, remote calendars, credentials, and scheduling runtime excluded |
| callback | 17.0.2.1 | **Verified** | Scoped authenticated Callback lifecycle in the matrix |
| callrecording | 17.0.3.9 | **Verified** | Scoped extension call-recording policy controls; no calls or media tested |
| cdr | 17.0.11.2 | **Out of scope** | Runtime/reporting call data is not configuration evidence |
| cel | 17.0.2.13 | **Out of scope** | Runtime/reporting event data is not configuration evidence |
| certman | 17.0.3.15 | **Deferred** | Secret-safe metadata design required before certificate/CA/CSR coverage |
| conferences | 17.0.3.2 | **Verified** | Scoped authenticated Conference lifecycle in the matrix |
| core | 17.0.18.51 | **Verified** | Scoped extensions, voicemail, inbound routes, and related controls named in the matrix |
| customappsreg | 17.0.1 | **Verified** | Scoped authenticated Custom Destinations lifecycle in the matrix |
| dashboard | 17.0.5 | **Out of scope** | Status/runtime presentation, not an independent Apply Config form target |
| fax | 17.0.3.5 | **Blocked** | Enabled GPL form lacks the reported maximum-channel control; old API smoke is not authenticated form coverage |
| featurecodeadmin | 17.0.2 | **Deferred** | Requires a collision-safe feature code owned by the synthetic lab module |
| filestore | 17.0.3 | **Blocked** | Requires reviewed Local-only directory ownership; remote credential-bearing drivers remain excluded |
| findmefollow | 17.0.4.13 | **Verified** | Scoped authenticated Follow Me lifecycle in the matrix |
| framework | 17.0.33.4 | **Deferred** | Advanced Settings semantic regression remains deferred; runtime/framework internals are out of scope |
| infoservices | 17.0.1.1 | **Out of scope** | No independent form; contributes Feature Codes and an Advanced Setting |
| ivr | 17.0.9 | **Verified** | Scoped authenticated IVR lifecycle in the matrix |
| logfiles | 17.0.5 | **Out of scope** | Runtime log viewer, not configuration evidence |
| miscapps | 17.0.3 | **Verified** | Scoped authenticated Misc Applications lifecycle in the matrix |
| miscdests | 17.0.1.1 | **Verified** | Scoped authenticated Misc Destinations lifecycle in the matrix |
| music | 17.0.7 | **Blocked** | Supported deletion recursively removes the category path; fixture cannot meet owned-cleanup boundary |
| paging | 17.0.4 | **Verified** | Scoped authenticated Paging metadata/membership lifecycle; no calls or endpoint runtime tested |
| parking | 17.0.2.7 | **Blocked** | GPL handler cannot create an owner-guarded custom lot without risking the existing default lot |
| pendingchanges | 17.0.2.9 | **Out of scope** | Observer-owned state is deliberately excluded so the tool does not report itself |
| pinsets | 17.0.4 | **Verified** | Scoped authenticated PIN Set lifecycle with protected PIN values |
| pm2 | 17.0.3.4 | **Out of scope** | Process/runtime management, not configuration evidence |
| queues | 17.0.4 | **Verified** | Scoped authenticated Queue lifecycle in the matrix |
| recordings | 17.0.5 | **Verified** | Scoped authenticated synthetic System Recording lifecycle; no existing media inspected or played |
| ringgroups | 17.0.2.8 | **Verified** | Scoped authenticated Ring Group lifecycle in the matrix |
| sipsettings | 17.0.6.10 | **Blocked** | Legacy static POST does not preserve unrelated and credential-bearing fields; do not rerun it |
| soundlang | 17.0.5 | **Verified** | Custom-language metadata only; packages, uploads, prompts, media, and runtime language behavior excluded |
| timeconditions | 17.0.1.19 | **Verified** | Scoped Time Groups/Conditions and override lifecycle in the matrix |
| ucp | 17.0.10 | **Out of scope as an independent form** | Tested UCP assignment/login policy is owned by User Management; UCP runtime/session state is excluded |
| userman | 17.0.7.1 | **Verified** | Scoped profile, extension assignment, and UCP login controls; generic disable and absent commercial MFA remain unavailable |
| voicemail | 17.0.5.34 | **Verified** | Scoped Core mailbox/voicemail fields and structured `voicemail.conf` evidence in the matrix |
| whatchangedlab | 17.0.0.1 | **Out of product scope** | Synthetic lab-only module used for fixture isolation |

## Closure result

All modules enabled in this canonical lab inventory have a terminal status.
This closes the module-classification portion of discovery, not the release:

- deferred and blocked rows retain their exact reopening condition;
- absent commercial and third-party modules remain separate disposable-fixture
  work, not a reason to claim coverage;
- the watcher payload has changed while still reporting version `0.1.13`;
- versioning and exact-candidate release gates require separate authorization
  before signing or publication.
