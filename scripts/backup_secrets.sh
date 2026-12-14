#!/usr/bin/env bash
# Secure backup of the secret-encryption key. Keep the destination offline or
# access-restricted; losing this key makes encrypted credentials unrecoverable.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="${1:-$ROOT/backups/secrets}"

mkdir -p "$(dirname "$DEST")"
install -m 600 "$ROOT/data/secrets.key" "$DEST"
echo "Key backed up to $DEST (mode 600)"
