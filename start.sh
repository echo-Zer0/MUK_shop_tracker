#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT_DIR/web_and_backend"
APP_DIR="$ROOT_DIR/app"

RUN_ANDROID=1
for arg in "$@"; do
  case "$arg" in
    --no-android) RUN_ANDROID=0 ;;
    *)
      echo "Unknown option: $arg"
      echo "Usage: ./start.sh [--no-android]"
      exit 1
      ;;
  esac
done

FLASK_PID=""
METRO_PID=""

cleanup() {
  echo ""
  echo "Stopping development services..."
  if [[ -n "$METRO_PID" ]] && kill -0 "$METRO_PID" 2>/dev/null; then
    kill "$METRO_PID" 2>/dev/null || true
  fi
  if [[ -n "$FLASK_PID" ]] && kill -0 "$FLASK_PID" 2>/dev/null; then
    kill "$FLASK_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

echo "=== [1/4] Preparing Flask backend ==="
cd "$BACKEND_DIR"
if [[ ! -d "venv" ]]; then
  python3 -m venv venv
  ./venv/bin/pip install -r requirements.txt
fi
if [[ ! -f ".env" ]]; then
  cp .env.example .env
  echo "Created web_and_backend/.env from .env.example"
fi

./venv/bin/flask db upgrade

if ss -tln 2>/dev/null | grep -q ':5000 '; then
  echo "Port 5000 is already in use; assuming Flask backend is already running."
else
  ./venv/bin/flask run --host 0.0.0.0 --port 5000 --debug &
  FLASK_PID=$!
  echo "Started Flask backend (PID $FLASK_PID) at http://localhost:5000"
fi

echo "=== [2/4] Preparing React Native app ==="
cd "$APP_DIR"
if [[ ! -d "node_modules" ]]; then
  npm install
fi

HAS_DEVICE=0
if command -v adb >/dev/null 2>&1; then
  if adb devices | awk 'NR>1 && $2=="device" {found=1} END {exit !found}'; then
    HAS_DEVICE=1
    echo "=== [3/4] Setting up USB adb reverse (5000 & 8081) ==="
    adb reverse tcp:5000 tcp:5000
    adb reverse tcp:8081 tcp:8081
  else
    echo "=== [3/4] No authorized USB Android device detected (skipping adb reverse) ==="
  fi
else
  echo "=== [3/4] adb not found in PATH (skipping adb reverse) ==="
fi

echo "=== [4/4] Starting Metro bundler ==="
if ss -tln 2>/dev/null | grep -q ':8081 '; then
  echo "Port 8081 is already in use; assuming Metro is already running."
else
  npx react-native start &
  METRO_PID=$!
  sleep 2
fi

if [[ "$RUN_ANDROID" -eq 1 && "$HAS_DEVICE" -eq 1 ]]; then
  echo "Building and launching Android app on connected device..."
  npx react-native run-android --no-packager
fi

echo ""
echo "Development stack ready:"
echo "  - Admin portal: http://localhost:5000"
echo "  - Metro bundler: http://localhost:8081"
echo "Press Ctrl+C to stop services started by this script."

wait
