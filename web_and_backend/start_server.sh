#!/usr/bin/env bash

set -Eeuo pipefail

DEBUG_MODE=0
for arg in "$@"; do
    case "$arg" in
        --debug|-d)
            DEBUG_MODE=1
            ;;
        *)
            echo "Usage: $0 [--debug]" >&2
            exit 1
            ;;
    esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

VENV_DIR="$SCRIPT_DIR/venv"
LOG_DIR="$SCRIPT_DIR/logs"
LOG_FILE="$LOG_DIR/server.log"
REQUIREMENTS_FILE="$SCRIPT_DIR/requirements.txt"
REQUIREMENTS_HASH_FILE="$VENV_DIR/.requirements.sha256"
ENV_FILE="$SCRIPT_DIR/.env"
ENV_EXAMPLE_FILE="$SCRIPT_DIR/.env.example"

STORAGE_ROOT="$(realpath -m "$SCRIPT_DIR/../storage")"
DB_DIR="$STORAGE_ROOT/db"
RECORDINGS_DIR="$STORAGE_ROOT/recordings"
QR_DIR="$STORAGE_ROOT/qr"

mkdir -p "$LOG_DIR" "$DB_DIR" "$RECORDINGS_DIR" "$QR_DIR"

# Stream output to both the terminal and server.log, and clean up background tee on exit.
exec > >(tee -a "$LOG_FILE") 2>&1
cleanup() {
    local exit_code=$?
    jobs -p | xargs -r kill 2>/dev/null || true
    exit "$exit_code"
}
trap cleanup EXIT

echo ""
echo "============================================================"
echo "MUK Shop Tracker backend startup: $(date '+%Y-%m-%d %H:%M:%S %Z')"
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
GUNICORN="$VENV_DIR/bin/gunicorn"

# Only python and pip exist in a fresh venv before installing requirements.
if [[ ! -x "$PYTHON" || ! -x "$PIP" ]]; then
    echo "ERROR: Virtual environment in '$VENV_DIR' is incomplete (missing python or pip)." >&2
    echo "Remove '$VENV_DIR' and re-run this script." >&2
    exit 1
fi

if [[ ! -f "$REQUIREMENTS_FILE" ]]; then
    echo "ERROR: requirements.txt not found at '$REQUIREMENTS_FILE'." >&2
    exit 1
fi

requirements_hash="$("$PYTHON" -c \
    'import hashlib, pathlib, sys; print(hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest())' \
    "$REQUIREMENTS_FILE"
)"
installed_hash=""
if [[ -f "$REQUIREMENTS_HASH_FILE" ]]; then
    installed_hash="$(cat "$REQUIREMENTS_HASH_FILE")"
fi

if [[ "$requirements_hash" != "$installed_hash" || ! -x "$FLASK" || ! -x "$GUNICORN" ]]; then
    echo "Installing/updating Python dependencies (including Gunicorn)..."
    "$PIP" install --upgrade pip
    "$PIP" install -r "$REQUIREMENTS_FILE" gunicorn
    printf '%s\n' "$requirements_hash" > "$REQUIREMENTS_HASH_FILE"
fi

if [[ ! -x "$FLASK" || ! -x "$GUNICORN" ]]; then
    echo "ERROR: Required binaries ('flask' or 'gunicorn') are missing in '$VENV_DIR/bin'." >&2
    exit 1
fi

if [[ ! -f "$ENV_FILE" ]]; then
    if [[ ! -f "$ENV_EXAMPLE_FILE" ]]; then
        echo "ERROR: .env is missing and .env.example was not found." >&2
        exit 1
    fi
    cp "$ENV_EXAMPLE_FILE" "$ENV_FILE"
    chmod 600 "$ENV_FILE"
    echo "Created .env from .env.example — review secrets before production."
fi

set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a

export SQLITE_DB_PATH="${SQLITE_DB_PATH:-$DB_DIR/shop_tracker.db}"
export RECORDINGS_DIR="${RECORDINGS_DIR:-$RECORDINGS_DIR}"
export QR_DIR="${QR_DIR:-$QR_DIR}"

echo "Applying database migrations..."
"$FLASK" --app wsgi db upgrade

if [[ "$DEBUG_MODE" -eq 1 ]]; then
    BIND_HOST="${HOST:-0.0.0.0}"
    BIND_PORT="${PORT:-5000}"
    export FLASK_DEBUG=1
    echo "Starting Flask in DEBUG mode on http://${BIND_HOST}:${BIND_PORT}"
    echo "Storage: $STORAGE_ROOT"
    echo "Logs: $LOG_FILE"
    exec "$FLASK" --app wsgi run --debug --host "$BIND_HOST" --port "$BIND_PORT"
fi

BIND_HOST="${HOST:-127.0.0.1}"
BIND_PORT="${PORT:-8000}"
WORKERS="${WORKERS:-2}"
THREADS="${THREADS:-2}"
TIMEOUT="${TIMEOUT:-60}"

echo "Starting Gunicorn on http://${BIND_HOST}:${BIND_PORT} (workers=${WORKERS}, threads=${THREADS})"
echo "Storage: $STORAGE_ROOT"
echo "Logs: $LOG_FILE"

exec "$GUNICORN" \
    --workers "$WORKERS" \
    --threads "$THREADS" \
    --timeout "$TIMEOUT" \
    --bind "${BIND_HOST}:${BIND_PORT}" \
    --access-logfile - \
    --error-logfile - \
    wsgi:app
