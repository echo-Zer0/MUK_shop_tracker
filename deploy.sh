#!/usr/bin/env bash
set -Eeuo pipefail

APP_ROOT="/var/www/shop-tracker"
BACKEND_DIR="$APP_ROOT/web_and_backend"

cd "$APP_ROOT"
git pull --ff-only origin main

cd "$BACKEND_DIR"
if [[ ! -x "venv/bin/python" ]]; then
    echo "Creating backend virtual environment..."
    python3 -m venv venv
fi

if [[ ! -x "venv/bin/pip" ]]; then
    echo "ERROR: venv was created but venv/bin/pip is missing." >&2
    echo "Install the system Python venv package and run deploy.sh again." >&2
    exit 1
fi

echo "Installing backend dependencies..."
venv/bin/pip install -r requirements.txt gunicorn

echo "Restarting Shop Tracker service..."
sudo systemctl restart shop-tracker.service
sudo systemctl status shop-tracker.service --no-pager
