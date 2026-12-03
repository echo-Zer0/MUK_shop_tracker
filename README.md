# Shop Visit Tracker

A field-employee shop visit tracking system with a Flask + SQLite admin web portal (`web_and_backend/`) and a React Native CLI TypeScript mobile app (`app/`).

## Overview

- **Admin Web Portal (`web_and_backend/`)**: Server-rendered Jinja2 UI with local CSS (no CDN). Manages primary-admin approval of new admins, shops, QR PNGs & A4 printable QR sheets, atomic two-step JSON bulk import, employees, employee password-reset approvals, dashboard metrics (including **Shops not visited this week**), and visit review with inline audio playback and GPS flags.
- **Mobile App (`app/`)**: React Native CLI (TypeScript) Android-first app. Employees log in, scan `SHOPTRACK:<qr_token>` QR codes, record a 3–30 second AAC `.m4a` voice note with best-effort GPS (10 s timeout), and submit through a persistent offline-first upload queue.

## Quick Start

### 1. Backend (`web_and_backend/`)

```bash
cd web_and_backend
python -m venv venv
# Windows: venv\Scripts\activate
# macOS/Linux:
source venv/bin/activate

pip install -r requirements.txt
cp .env.example .env      # Windows: copy .env.example .env
flask db upgrade
flask seed-demo           # optional: creates 3 demo employees, 10 shops, 3 sample visits
flask run --host 0.0.0.0 --port 5000
```

Open `http://localhost:5000/register` to create the first (primary) admin account, or run `flask create-admin`.

### 2. Mobile App (`app/`)

See [RUNNING.md](RUNNING.md) for full USB `adb reverse` and device setup steps.

```bash
cd app
npm install
adb reverse tcp:5000 tcp:5000
adb reverse tcp:8081 tcp:8081
npx react-native start
# In another terminal:
npx react-native run-android
```

#### iOS Notes (secondary)

Building for iOS requires macOS with Xcode and CocoaPods (`cd app/ios && pod install`, then `npx react-native run-ios`). Ensure `NSCameraUsageDescription`, `NSMicrophoneUsageDescription`, and `NSLocationWhenInUseUsageDescription` are present in `app/ios/ShopTracker/Info.plist` before archiving on macOS.

## Environment Variables (`web_and_backend/.env`)

Copy `web_and_backend/.env.example` to `web_and_backend/.env` and set a strong `SECRET_KEY`:

| Variable | Default | Description |
|---|---|---|
| `SECRET_KEY` | `change-me-to-a-long-random-secret` | Flask session & JWT HMAC signing secret (use >= 32 random bytes in production) |
| `TIMEZONE` | `Asia/Dhaka` | Display timezone & Monday–Sunday week / `day_of_week` boundary timezone |
| `MAX_AUDIO_MB` | `2` | Maximum accepted `.m4a` recording size in megabytes |
| `GPS_RADIUS_DEFAULT_M` | `150` | Default geofence radius in meters when shop `radius_m` is unset |
| `TOKEN_EXPIRY_DAYS` | `30` | Mobile JWT lifetime in days |
| `RESET_WINDOW_HOURS` | `24` | Validity window for employee password-reset requests |
| `DUPLICATE_WINDOW_MINUTES` | `5` | Window in minutes that triggers the `duplicate_window` flag |
| `RETENTION_DAYS` | `30` | Default retention days for `flask cleanup-recordings` |
| `SESSION_COOKIE_SECURE` | `0` | Set to `1` in production behind HTTPS |

## Retention Cleanup Cron

Run daily at 03:00 to delete audio files older than 30 days while keeping visit rows:

```cron
0 3 * * * cd /path/to/shop-tracker/web_and_backend && /path/to/shop-tracker/web_and_backend/venv/bin/flask cleanup-recordings --days 30
```

## Pinned Mobile Versions

- `react`: `18.3.1`
- `react-native`: `0.76.9`
- `react-native-vision-camera`: `4.6.4`
- `react-native-audio-recorder-player`: `3.6.11`
- `react-native-geolocation-service`: `5.3.1`
- `@react-native-community/netinfo`: `11.4.1`
- `react-native-keychain`: `9.2.2`
- `react-native-fs`: `2.20.0`
- `@react-native-async-storage/async-storage`: `2.1.0`
- `@react-navigation/native`: `7.0.14`
- `@react-navigation/native-stack`: `7.2.0`
- `react-native-screens`: `4.4.0`
- `react-native-safe-area-context`: `5.1.0`
- `axios`: `1.7.9`
- `uuid`: `11.0.3` + `react-native-get-random-values`: `1.11.0`

## Decisions

1. **Session cookie `Secure` flag configurable via `SESSION_COOKIE_SECURE`**: Defaults to `0` so local admin access over `http://localhost:5000` (and local Wi-Fi during development) works out of the box, while keeping `HttpOnly=True` and `SameSite=Lax`. Set `SESSION_COOKIE_SECURE=1` behind HTTPS in production.
2. **React Native `0.76.9` with `newArchEnabled=false` and pre-Nitro library pins**: Pinned `react-native-vision-camera@4.6.4` and `react-native-audio-recorder-player@3.6.11` with `newArchEnabled=false` in `app/android/gradle.properties` instead of v5/v4 Nitro releases so all Android native modules (`react-native-fs`, `react-native-geolocation-service`, `react-native-keychain`, audio, camera) link cleanly without Nitro C++/CMake build conflicts.
3. **Anti-enumeration `reset-status` for dummy tokens**: `POST /api/auth/forgot-password` returns a dummy random-looking `reset_token` when an email does not exist, and `POST /api/auth/reset-status` returns `{"status": "pending"}` for unrecognized tokens so an attacker cannot distinguish valid from non-existent emails by chaining the two endpoints.
4. **Offline fallback after QR scan**: `ScannerScreen` calls `POST /api/qr/verify` when online to display the shop name; if the network is unreachable during scanning, it offers a "Record Offline Anyway" option so field workers in dead zones can still record and queue the visit (the server still validates `qr_token` on upload).
5. **Included `tzdata` in `requirements.txt`**: Ensures Python `zoneinfo.ZoneInfo("Asia/Dhaka")` resolves reliably on Windows PCs without OS timezone data.
6. **Admin edits & password resets inline in `/employees`**: Implemented per-employee edit and manual password reset forms using native HTML `<details>` panels inside `/employees` so the admin portal requires zero frontend build tools or external JS.

## Known Limitations

- Audio validation checks `.m4a` extension, MIME type (`audio/mp4`, `audio/m4a`, `audio/x-m4a`), non-empty content, and size (`<= MAX_AUDIO_MB`), rather than running `ffprobe` on the server; duration (`3..31` seconds) is validated against client-reported `duration_seconds`.
- The React Native app was verified with TypeScript (`npx tsc --noEmit`) and ESLint (`npm run lint`) on Linux; an end-to-end Android APK build and live USB phone run were not executed in this headless environment without a connected phone.
- iOS native permission strings in `app/ios/ShopTracker/Info.plist` and CocoaPods installation must be finalized on macOS with Xcode.

## Manual End-to-End Test Checklist

- [ ] Start backend (`flask db upgrade`, `flask seed-demo`, `flask run --host 0.0.0.0 --port 5000`).
- [ ] Register first admin at `/register` -> verify automatic primary admin login and dashboard access.
- [ ] Register second admin at `/register` -> verify pending message and login blocked until primary approves at `/admins`.
- [ ] Open `/shops/qr-print` and verify A4 QR grid renders shop names under each `SHOPTRACK:` QR.
- [ ] Connect Android phone over USB (`adb reverse tcp:5000 tcp:5000` and `adb reverse tcp:8081 tcp:8081`), run `npx react-native run-android`.
- [ ] Log in as `rahim@demo.local` (`Demo@1234`), scan a seeded shop QR, record 5–30 s, submit, and confirm date, day of week, time (`Asia/Dhaka`), shop/manager info, GPS flags, and playable `<audio>` in `/visits`.
- [ ] Stop Flask (or toggle airplane mode), submit another visit -> verify `"Saved, will upload when online"` and entry in **Pending Uploads**; restart Flask / reconnect -> verify automatic single upload (no duplicate).
- [ ] Confirm visited shop drops off **"Shops not visited this week"** on `/`.
- [ ] Test **Forgot Password**: request reset in app, approve in `/password-resets`, set new password in app, verify old token is rejected and new password logs in.
