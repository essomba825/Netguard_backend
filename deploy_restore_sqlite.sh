#!/usr/bin/env bash
# Restaure la base SQLite locale publiée sur GitHub, puis redémarre Django.
# À exécuter sur le serveur AWS, dans le dossier du backend.
#
# Exemple :
#   APP_DIR=/var/www/netguard_backend SERVICE=netguard ./deploy_restore_sqlite.sh
set -euo pipefail

APP_DIR="${APP_DIR:-$(cd "$(dirname "$0")" && pwd)}"
SERVICE="${SERVICE:-netguard}"
BRANCH="${BRANCH:-main}"
REMOTE="${REMOTE:-origin}"

cd "$APP_DIR"

if [ ! -f db.sqlite3 ]; then
  echo "db.sqlite3 introuvable dans $APP_DIR" >&2
  exit 1
fi

BACKUP="db.sqlite3.backup.$(date +%Y%m%d-%H%M%S)"
cp db.sqlite3 "$BACKUP"
echo "Sauvegarde créée : $APP_DIR/$BACKUP"

SUDO=""
if command -v systemctl >/dev/null 2>&1; then
  if [ "$(id -u)" -ne 0 ]; then
    SUDO="sudo"
  fi
  $SUDO systemctl stop "$SERVICE" 2>/dev/null || true
fi

git fetch "$REMOTE" "$BRANCH"
git checkout "$REMOTE/$BRANCH" -- db.sqlite3
echo "db.sqlite3 restaurée depuis $REMOTE/$BRANCH"

if [ -d venv ]; then
  # shellcheck disable=SC1091
  source venv/bin/activate
elif [ -d .venv ]; then
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi

python manage.py migrate --noinput

if command -v systemctl >/dev/null 2>&1; then
  $SUDO systemctl start "$SERVICE" 2>/dev/null || true
  $SUDO systemctl status "$SERVICE" --no-pager 2>/dev/null || true
fi

echo "Base SQLite restaurée et Django redémarré."
