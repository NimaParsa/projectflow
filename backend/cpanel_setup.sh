#!/usr/bin/env bash
# ProjectFlow PMIS - install / update on cPanel shared hosting (Setup Python App + MariaDB).
#
# Run it in cPanel Terminal (or SSH) INSIDE the application's virtualenv, from the backend folder:
#   source ~/virtualenv/pmis/backend/3.11/bin/activate && cd ~/pmis/backend
#   bash cpanel_setup.sh pmis.example.com     (guide: docs/guides/راهنمای-نصب-روی-cPanel.txt)
#
# Safe to run again (e.g. after uploading a new version): it never overwrites an existing .env,
# never deletes data, and re-applies passenger_wsgi.py, packages, migrations and static files.
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT_DIR="$(dirname "$APP_DIR")"            # ~/pmis
HOME_DIR="${PMIS_HOME:-$HOME}"
CPUSER="$(whoami)"
DOMAIN="${1:-}"
cd "$APP_DIR"

say()  { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
fail() { printf '\n\033[1;31mERROR: %s\033[0m\n' "$*"; exit 1; }

# ---------------------------------------------------------------- checks
say "Checking the environment"
[ -n "${VIRTUAL_ENV:-}" ] || fail "Not inside the virtualenv. First run the 'source .../bin/activate && cd ...' line shown in cPanel -> Setup Python App."
python - <<'PY' || fail "Python 3.10 or newer is required. Recreate the application with Python 3.11 or 3.12."
import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)
PY
case "$APP_DIR" in
  "$HOME_DIR/public_html"*) fail "The code is inside public_html ($APP_DIR). Move the pmis folder to $HOME_DIR/pmis." ;;
esac
for d in "$HOME_DIR"/*/; do   # a (sub)domain document root has the same name as the domain, e.g. ~/pmis.example.com
  d="${d%/}"
  case "$(basename "$d")" in *.*)
    case "$APP_DIR/" in "$d/"*) fail "The code is inside the document root of a domain ($d), so it could be downloaded from the internet. Move it to $HOME_DIR/pmis/backend." ;; esac ;;
  esac
done
[ -f "$ROOT_DIR/frontend_dist/index.html" ] || fail "$ROOT_DIR/frontend_dist/index.html not found. Upload/move the frontend_dist folder next to backend."
echo "OK: user $CPUSER, code in $APP_DIR, Python $(python -c 'import platform; print(platform.python_version())')"

# ---------------------------------------------------------------- folders
say "Creating data folders"
mkdir -p "$HOME_DIR/pmis_files" "$HOME_DIR/pmis_cache" "$HOME_DIR/pmis_logs" "$HOME_DIR/pmis_backups" "$APP_DIR/tmp"
chmod 700 "$HOME_DIR/pmis_files" "$HOME_DIR/pmis_backups"

# ---------------------------------------------------------------- passenger + manage.py
say "Writing passenger_wsgi.py (cPanel replaces it when the application is created)"
cat > "$APP_DIR/passenger_wsgi.py" <<'EOF'
"""cPanel "Setup Python App" (Phusion Passenger) entry point. Rewritten by cpanel_setup.sh."""
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.cpanel")

from config.wsgi import application  # noqa: E402,F401
EOF
sed -i 's/config\.settings\.dev/config.settings.cpanel/' "$APP_DIR/manage.py"
export DJANGO_SETTINGS_MODULE=config.settings.cpanel

# ---------------------------------------------------------------- packages
say "Installing Python packages (a few minutes)"
pip install --quiet --upgrade pip
pip install --quiet --no-cache-dir -r requirements/cpanel.txt

# ---------------------------------------------------------------- .env
if [ -f "$APP_DIR/.env" ]; then
  say ".env already exists - kept as it is"
else
  say "Creating .env"
  [ -n "$DOMAIN" ] || read -r -p "Domain or subdomain of the app (e.g. pmis.example.com): " DOMAIN
  [ -n "$DOMAIN" ] || fail "A domain is required."
  DBNAME="${PMIS_DBNAME:-}"; DBUSER="${PMIS_DBUSER:-}"
  [ -n "$DBNAME" ] || read -r -p "Database name [${CPUSER}_pmis]: " DBNAME </dev/tty || true
  [ -n "$DBUSER" ] || read -r -p "Database user [${CPUSER}_pmisuser]: " DBUSER </dev/tty || true
  PMIS_DOMAIN="$DOMAIN" PMIS_DBNAME="${DBNAME:-${CPUSER}_pmis}" PMIS_DBUSER="${DBUSER:-${CPUSER}_pmisuser}" \
  PMIS_ROOT="$ROOT_DIR" PMIS_HOMEDIR="$HOME_DIR" python - <<'PY'
import getpass, os, secrets, urllib.parse
e = os.environ
pw = e.get("PMIS_DB_PASSWORD") or getpass.getpass("Database password (not shown while typing): ")
if not pw:
    raise SystemExit("No password given.")
h, root, dom = e["PMIS_HOMEDIR"], e["PMIS_ROOT"], e["PMIS_DOMAIN"]
q = lambda s: urllib.parse.quote(s, safe="")
env = f"""DJANGO_SECRET_KEY={secrets.token_urlsafe(50)}
DJANGO_ALLOWED_HOSTS={dom}
CSRF_TRUSTED_ORIGINS=https://{dom}
APP_BASE_URL=https://{dom}
DATABASE_URL=mysql://{q(e['PMIS_DBUSER'])}:{q(pw)}@localhost:3306/{e['PMIS_DBNAME']}
FILE_STORAGE_ROOT={h}/pmis_files
STATIC_ROOT={root}/static
FRONTEND_DIST={root}/frontend_dist
CACHE_DIR={h}/pmis_cache
LOG_FILE={h}/pmis_logs/app.log
BACKUP_DIR={h}/pmis_backups
# Change to true after AutoSSL is active (https works), then restart the app.
SECURE_SSL_REDIRECT=false
BEHIND_PROXY=false
ATTACHMENT_MAX_MB=200
# E-mail notifications (optional):
# EMAIL_URL=smtp+ssl://no-reply%40example.com:PASSWORD@mail.example.com:465
# DEFAULT_FROM_EMAIL=ProjectFlow <no-reply@example.com>
# NOTIFICATION_EMAIL_ENABLED=true
"""
with open(".env", "w") as fh:
    fh.write(env)
os.chmod(".env", 0o600)
print("OK: .env written")
PY
fi

# ---------------------------------------------------------------- database + static
say "Checking settings and database connection"
python manage.py check
say "Creating / updating database tables"
python manage.py migrate --noinput
say "Collecting static files"
python manage.py collectstatic --noinput -v 0

# ---------------------------------------------------------------- restart + report
touch "$APP_DIR/tmp/restart.txt"
say "Health check"
python manage.py pmis_doctor || true

PY_BIN="$(command -v python)"
cat <<EOF

=====================================================================
 Done. Next steps:
 1) If this is a new installation, create the first administrator:
      python manage.py createsuperuser
 2) cPanel -> Setup Python App -> RESTART, then open https://${DOMAIN:-<your domain>}
 3) cPanel -> Cron Jobs (only once), add these two lines:

*/5 * * * * cd $APP_DIR && $PY_BIN manage.py run_periodic >/dev/null 2>&1
30 2 * * * cd $APP_DIR && $PY_BIN manage.py backup_data --keep 14 >> $HOME_DIR/pmis_logs/backup.log 2>&1

 4) After AutoSSL is active: set SECURE_SSL_REDIRECT=true in $APP_DIR/.env and RESTART.
=====================================================================
EOF
