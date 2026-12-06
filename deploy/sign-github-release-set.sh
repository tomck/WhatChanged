#!/usr/bin/env bash
# Run interactively on the FreePBX signing host. This script never exports a
# secret key and never contacts GitHub.
set -euo pipefail

subkey=${WHAT_CHANGED_SIGNING_SUBKEY:-}
bundle_dir=$(cd "$(dirname "$0")" && pwd)
unsigned_dir="$bundle_dir/unsigned"
output_dir="$bundle_dir/signed"
# shellcheck source=deploy/release-versions.sh
source "$bundle_dir/release-versions.sh"

if [[ ! -t 0 || ! -t 1 ]]; then
  echo 'Run this program from an interactive terminal so GPG pinentry can unlock the key.' >&2
  exit 1
fi
if [[ -z "$subkey" ]]; then
  echo 'Set WHAT_CHANGED_SIGNING_SUBKEY to the full fingerprint of the signing-capable subkey.' >&2
  exit 2
fi
if [[ -e "$output_dir" ]]; then
  echo "Refusing to replace existing output: $output_dir" >&2
  exit 1
fi
if [[ ! -x /usr/src/devtools/sign.php ]]; then
  echo 'FreePBX devtools sign.php was not found at /usr/src/devtools/sign.php.' >&2
  exit 1
fi

GPG_TTY=$(tty)
export GPG_TTY
sudo gpg --list-secret-keys "$subkey" >/dev/null
primary=$(sudo gpg --batch --with-colons --list-keys "$subkey" |
  awk -F: '$1 == "fpr" && !seen { print $10; seen = 1 }')
if [[ -z "$primary" ]]; then
  echo 'Could not resolve the primary public key for the selected signing subkey.' >&2
  exit 1
fi

preflight=$(mktemp /tmp/what-changed-release-signing.XXXXXX.asc)
work=$(mktemp -d /tmp/what-changed-release.XXXXXX)
trap 'rm -f "$preflight"; rm -rf "$work"' EXIT HUP INT TERM

echo 'Unlocking the signing subkey...'
# The unprivileged caller owns the temporary output file; only GPG needs root keyring access.
# shellcheck disable=SC2024
printf 'WhatChanged release signing preflight\n' |
  sudo env GPG_TTY="$GPG_TTY" gpg --local-user "${subkey}!" --armor --clearsign > "$preflight"
sudo gpg --verify "$preflight" >/dev/null

mkdir -p "$work/signed"
name="pendingchanges-$module_version.tgz"
source_archive="$unsigned_dir/$name"
module_stage="$work/module-shared"
test -s "$source_archive"
mkdir -p "$module_stage"
tar -xzf "$source_archive" -C "$module_stage"
test -f "$module_stage/pendingchanges/module.xml"
grep -q "<version>$module_version</version>" \
  "$module_stage/pendingchanges/module.xml"
rm -f "$module_stage/pendingchanges/module.sig"
# A distributable archive must use FreePBX's normal module signature.  The
# --local mode is deliberately host-specific: it creates a second signature
# under /etc/freepbx.secure and makes module.sig refer to that sidecar.  Such an
# archive reports "pendingchanges.sig missing" when installed on another PBX.
sudo env GPG_TTY="$GPG_TTY" /usr/src/devtools/sign.php \
  "$module_stage/pendingchanges" "$subkey"
test -s "$module_stage/pendingchanges/module.sig"
sudo gpg --verify "$module_stage/pendingchanges/module.sig" >/dev/null
manifest="$work/module-signature-manifest.txt"
# The unprivileged caller owns the staging directory; only GPG needs root keyring access.
# shellcheck disable=SC2024
sudo gpg --batch --decrypt "$module_stage/pendingchanges/module.sig" > "$manifest"
"$bundle_dir/check-module-signature-manifest.sh" "$manifest"
tar -C "$module_stage" -czf "$work/signed/$name" pendingchanges

cp "$unsigned_dir/what-changed-watcher-portable_$watcher_version.tar.gz" "$work/signed/"
cp "$unsigned_dir/what-changed-watcher_${watcher_version}_all.deb" "$work/signed/"
# The unprivileged caller owns the release staging directory; only GPG needs root keyring access.
# shellcheck disable=SC2024
sudo gpg --armor --export "$primary" > "$work/signed/WHAT_CHANGED_SIGNING_KEY.asc"
cp "$bundle_dir/RELEASE-README.md" "$work/signed/README.md"

release_files=(
  "pendingchanges-$module_version.tgz"
  "what-changed-watcher-portable_$watcher_version.tar.gz"
  "what-changed-watcher_${watcher_version}_all.deb"
  WHAT_CHANGED_SIGNING_KEY.asc
  README.md
)

(
  cd "$work/signed"
  sha256sum "${release_files[@]}" > SHA256SUMS
)

for name in "${release_files[@]}" SHA256SUMS; do
  sudo env GPG_TTY="$GPG_TTY" gpg --batch --yes --armor \
    --local-user "${subkey}!" --detach-sign \
    --output "$work/signed/$name.asc" "$work/signed/$name"
  sudo gpg --verify "$work/signed/$name.asc" "$work/signed/$name" >/dev/null
done

sudo chmod 0644 "$work/signed"/*
sudo chown "$(id -u):$(id -g)" "$work/signed"/*
mv "$work/signed" "$output_dir"
echo "Signed release set created at $output_dir"
