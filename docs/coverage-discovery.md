# Docker-only coverage discovery

Coverage discovery is diagnostic tooling for disposable FreePBX labs. It does
not change the production watcher's explicit source allowlist and refuses to
capture unless the repository's fixed Compose project is running on a local
Unix Docker context with healthy `database`, `pbx`, and `custom-watcher`
services and the expected named lab volumes.

Run it from the repository root:

```sh
./docker/coverage-discovery begin voicemail-email-2026-11-23
# Perform one setting change through an authenticated FreePBX form in the lab.
./docker/coverage-discovery compare voicemail-email-2026-11-23
```

To inspect module-owned configuration files, explicitly select a lowercase
module name on both commands. Only `.conf` and `.ini` files under that module's
`etc/` and `config/` directories are considered:

```sh
./docker/coverage-discovery begin voicemail-admin --module voicemail
./docker/coverage-discovery compare voicemail-admin --module voicemail
```

The diagnostic considers every bounded table in the disposable lab except an
explicit denylist of runtime, call-history, session, notification, password-
recovery, and repository-cache sources. This broader lab-only inventory is intentional: discovery
must be able to identify a configuration table that the production watcher's
allowlist does not know about yet. Table byte, row, and column limits are
enforced before values are fingerprinted; an over-limit source is reported as
excluded. Only named AstDB families, generated `*.conf` files, and explicitly
selected module configuration files are eligible outside that database scan.
The bounded AstDB list includes the `TC` family used by FreePBX Time Conditions
and the `PINSETS` family used by the tested PIN Sets module. The FreePBX
`module_xml` repository metadata cache is excluded because its timestamp changes
during Apply Config without representing a configured setting. The diagnostic
observed PIN Sets in AstDB and did not observe a module-specific generated file
in the tested FreePBX 17 lab; this is a scoped observation, not a claim about
other versions or installations. The harness still HMACs AstDB keys and values
and does not inspect other families.

The only persisted snapshot values are HMAC fingerprints using a random
per-case key. Row identifiers and AstDB keys are HMACed too. The key is created
with owner-only permissions and removed after `compare`; the ignored state
directory stores only those fingerprints and a report assembled from a strict
allowlist of source names, field names, counts, paths, and state flags. It does
not store request bodies, configuration values, mailbox numbers, email
addresses, names, passwords, PINs, tokens, cookies, sessions, or call data.
The local discovery state is ignored by Git at
`docker/coverage-discovery-state/`.

`setting_appeared_immediately_effective` is an observation flag: it is true
when the compared state changed and FreePBX's reload flag is not pending at the
end of capture. It does not prove that Asterisk loaded or applied the setting.
For voicemail, the watcher separately reports the parsed mailbox diff and
labels the settings as potentially immediate; a pending Apply Config remains a
separate state.

Observed areas are recorded in [coverage-matrix.md](coverage-matrix.md), while
[coverage-roadmap.md](coverage-roadmap.md) provides the finite inventory and
closure criteria for the discovery project. Only listed sources are observed;
this tool does not establish universal FreePBX or third-party module coverage.
Alternate configuration paths and modules absent from the canonical lab are
classified in
[coverage-ingress-ledger.md](coverage-ingress-ledger.md).
The one-row-per-enabled-module closure audit is in
[coverage-module-inventory.md](coverage-module-inventory.md).
