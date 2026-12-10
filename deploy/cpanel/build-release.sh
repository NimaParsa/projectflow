#!/usr/bin/env bash
# Builds the cPanel release zip: backend code + pre-built React app (the server needs no Node.js).
# Usage (on a machine with Node 20+ and Python 3.10+):  deploy/cpanel/build-release.sh [version]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
VERSION="${1:-1.0.0}"
OUT="$ROOT/dist-release"
NAME="projectflow-cpanel-$VERSION"
rm -rf "$OUT/$NAME" && mkdir -p "$OUT/$NAME"
(cd "$ROOT/frontend" && npm ci --no-audit --no-fund && npm run build)
cp -r "$ROOT/frontend/dist" "$OUT/$NAME/frontend_dist"
rsync -a --exclude '__pycache__' --exclude '.env' --exclude 'storage_data' --exclude 'staticfiles' --exclude '.pytest_cache' --exclude '.ruff_cache' --exclude 'tmp' \
  "$ROOT/backend/" "$OUT/$NAME/backend/"
cp "$ROOT/deploy/cpanel/env.cpanel.example" "$OUT/$NAME/backend/.env.example"
# On the host manage.py (cron, Terminal) must use the cPanel settings, like passenger_wsgi.py does.
sed -i 's/config.settings.dev/config.settings.cpanel/' "$OUT/$NAME/backend/manage.py"
cp -r "$ROOT/docs/guides" "$OUT/$NAME/guides"
(cd "$OUT" && rm -f "$NAME.zip" && zip -qr "$NAME.zip" "$NAME")
echo "Release: $OUT/$NAME.zip"
