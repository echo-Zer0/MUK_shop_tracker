#!/usr/bin/env bash

set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

VENV_DIR="$SCRIPT_DIR/venv"
LOG_DIR="$SCRIPT_DIR/logs"
LOG_FILE="$LOG_DIR/server.log"
REQUIREMENTS_FILE="$SCRIPT_DIR/requirements.txt"
REQUIREMENTS_HASH_FILE="$VENV_DIR/.requirements.sha256"

mkdir -p "$LOG_DIR"

# Send setup and server output to both the terminal and a persistent log file.
exec > >(tee -a "$LOG_FILE") 2>&1

echo
echo "============================================================"
echo "Shop Tracker backend startup: $(date '+%Y-%m-%d %H:%M:%S %Z')"
echo "============================================================"

if ! command -v python3 >/dev/null 2>&1; then
    echo "ERROR: python3 is required but was not found in PATH." >&2
    exit 1
fi

if [[ ! -d "$VENV_DIR" ]]; then
    echo "Creating Python virtual environment..."
    python3 -m venv "$VENV_DIR"
fi

PYTHON="$VENV_DIR/bin/python"
PIP="$VENV_DIR/bin/pip"
FLASK="$VENV_DIR/bin/flask"

if [[ ! -x "$PYTHON" || ! -x "$PIP" || ! -x "$FLASK" ]]; then
    echo "ERROR: the virtual environment is incomplete. Remove '$VENV_DIR' and run this script again." >&2
    exit 1
fi

requirements_hash="$("$PYTHON" -c \
    'import hashlib, pathlib; print(hashlib.sha256(pathlib.Path("requirements.txt").read_bytes()).hexdigest())'
)"
installed_hash=""
if [[ -f "$REQUIREMENTS_HASH_FILE" ]]; then
    installed_hash="$(cat "$REQUIREMENTS_HASH_FILE")"
fi

if [[ "$requirements_hash" != "$installed_hash" ]]; then
    echo "Installing/updating Python dependencies..."
    "$PIP" install -r "$REQUIREMENTS_FILE"
    printf '%s\n' "$requirements_hash" > "$REQUIREMENTS_HASH_FILE"
else
    echo "Python dependencies are already up to date."
fi

if [[ ! -f "$SCRIPT_DIR/.env" ]]; then
    if [[ ! -f "$SCRIPT_DIR/.env.example" ]]; then
        echo "ERROR: .env.example was not found." >&2
        exit 1
    fi
    cp "$SCRIPT_DIR/.env.example" "$SCRIPT_DIR/.env"
    echo "Created .env from .env.example."
fi

mkdir -p "$SCRIPT_DIR/../storage/db" \
         "$SCRIPT_DIR/../storage/recordings" \
         "$SCRIPT_DIR/../storage/qr"

echo "Applying database migrations..."
"$FLASK" --app wsgi db upgrade

HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-5000}"

echo "Starting Flask server on http://${HOST}:${PORT}"
echo "Logs: $LOG_FILE"
echo "Press Ctrl+C to stop the server."

exec "$FLASK" --app wsgi run \
    --host "$HOST" \
    --port "$PORT" \
    --no-debugger \
    --no-reload
