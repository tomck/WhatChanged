# GitHub release runbook

WhatChanged uses one reviewed source commit for a coordinated release set. The
module implementation and archive are shared across FreePBX 14–17. Generated
archives are GitHub Release assets and are not committed as source files.

## Tags and assets

| Tag | FreePBX target | Primary asset | Watcher asset |
| --- | --- | --- | --- |
| `pendingchanges-17.0.3.0` | 14–17 | `pendingchanges-17.0.3.0.tgz` with embedded watcher | Optional Debian and portable 0.1.14 packages |

One module tag identifies the source commit. Version 17.0.2.8 and later are
normal public releases and explicitly update GitHub's Latest pointer. Passing
the Docker gates is representative compatibility, not a claim that every
third-party FreePBX module or state store is covered.

## 1. Build the unsigned signing bundle

Run the complete unsigned-candidate gate first. Commit the reviewed release
source, then assemble the exact files that will be transferred to the isolated
signing host. Hold the annotated release tag until the signed set returns and
verifies:

```sh
./docker/release-candidate-gate.sh
./scripts/package-watcher.sh
./scripts/package-release-signing-bundle.sh
```

The gate runs Apache and nginx FreePBX 17 plus the legacy PHP and real-image
checks, and records logs, source identity, final unsigned artifact checksums,
and pass/fail state under `dist/release-gates/`. A missing leg, failed child
gate, missing final artifact, or interrupted run cannot produce a passing
summary.

The final command creates `dist/what-changed-signing-17.0.3.0.tar.gz`. It contains
the single shared module, both watcher formats, the interactive signing
program, and release instructions. It never contains a private key.

## 2. Sign interactively

Copy the signing bundle to the FreePBX signing host, extract it as the normal
administrator, and run:

```sh
tar -xzf what-changed-signing-17.0.3.0.tar.gz
cd what-changed-signing-17.0.3.0
export WHAT_CHANGED_SIGNING_SUBKEY='<full signing-subkey fingerprint>'
./sign.sh
```

The signing host supplies the signing-capable subkey through the environment;
the repository does not prescribe a maintainer's personal key. The signer first
unlocks that key through a real terminal, then creates a FreePBX `module.sig`
inside the module archive, detached OpenPGP signatures for every release
asset, and a signed checksum manifest. The output is the `signed/` directory.
Until the maintainer's primary key is certified by Sangoma, stock FreePBX
systems may still describe the distributable module signature as using an
untrusted or invalid key; the cryptographic signature and checksum can still
be verified independently. A release must never use FreePBX's `--local` mode,
because that makes the archive depend on a PBX-specific sidecar.

## 3. Retrieve and verify

Place the returned directory at `dist/signed-release`, then verify it in an
isolated temporary GPG home:

```sh
./scripts/verify-github-release-set.sh dist/signed-release
```

The verifier checks every checksum and detached signature, checks each embedded
FreePBX `module.sig`, confirms every module version, and refuses a bundle that
contains an OpenPGP private-key block.

## 4. Publish after review

After the signed set verifies, create the annotated tag on the release commit.
The publishing program refuses a dirty tree, a tag that does not point to the
current commit, a missing signature, or an existing GitHub release. After the
signed set has been reviewed:

```sh
git tag -a pendingchanges-17.0.3.0 -m 'Pending Changes Tripwire 17.0.3.0'
./scripts/publish-github-releases.sh dist/signed-release-17.0.3.0
```

It verifies the active GitHub identity, pushes `main` and the module tag,
creates one normal public release containing the module and both watcher
package formats, and fails unless GitHub reports that tag as Latest.
