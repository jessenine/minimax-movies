#!/usr/bin/env bash
# sync-scripts.sh — refresh the local copy of the bigpowers validation scripts.
#
# `bigpowers init` symlinks scripts/ into the package, which fails with EPERM on the
# Y: SMB share. The scripts are therefore copied in place and refreshed by this
# script whenever the bigpowers package is updated.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PKG="${BIGPOWERS_PKG:-C:/Users/shade/.pi/agent/npm/node_modules/bigpowers}"

if [[ ! -d "$PKG/scripts" ]]; then
  echo "sync-scripts: bigpowers package not found at $PKG" >&2
  echo "set BIGPOWERS_PKG=/path/to/bigpowers and retry" >&2
  exit 1
fi

rm -rf "$REPO_ROOT/scripts"
cp -R "$PKG/scripts" "$REPO_ROOT/scripts"
chmod +x "$REPO_ROOT"/scripts/*.sh 2>/dev/null || true
echo "sync-scripts: copied $(find "$REPO_ROOT/scripts" -name '*.sh' | wc -l) scripts from $PKG"
