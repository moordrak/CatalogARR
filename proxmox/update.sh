#!/usr/bin/env bash
# Becomes the "update" command in the container: downloads the latest version and installs it. The data stays.
set -euo pipefail
REPO="${CATALOGARR_REPO:-moordrak/CatalogARR}" BRANCH="${CATALOGARR_BRANCH:-main}"
[[ $EUID -eq 0 ]] || { echo "Run this as root."; exit 1; }
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
curl -fsSL --retry 3 "https://github.com/$REPO/archive/refs/heads/$BRANCH.tar.gz" | tar xz -C "$T" --strip-components=1 --no-same-owner
cd "$T"
bash install.sh
install -m 755 proxmox/update.sh /usr/bin/update
echo "CatalogARR is up to date."
