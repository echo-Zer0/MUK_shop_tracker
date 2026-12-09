# architecture.md

## 1. Stack (fixed)

| Layer | Choice |
|---|---|
| Backend + admin web | Flask (Python 3.11+), Flask-SQLAlchemy, Flask-Migrate, Flask-WTF (CSRF), Flask-Limiter, Jinja2 |
| Database | SQLite (WAL mode, `PRAGMA foreign_keys=ON`) |
| Auth (mobile) | Signed bearer token (PyJWT or itsdangerous) with `employee_id` + `token_version` |
| Auth (admin) | Flask session cookie |
| QR images | `qrcode` + `Pillow` |
| Tests | pytest |
| Mobile | React Native CLI (NOT Expo), TypeScript |

## 2. Folder structure

```
shop-tracker/
├── feature.md
├── architecture.md
├── RUNNING.md                  # how to run on PC + USB phone
├── README.md                   # setup, cron, test checklist
├── .gitignore                  # storage/, .env, node_modules, venv, etc.
├── app/                        # React Native CLI app (TypeScript)
│   ├── src/
│   │   ├── config.ts           # API_BASE_URL in ONE place
│   │   ├── api/                # axios client, auth, visits
│   │   ├── screens/            # Login, ForgotPassword, Home, Scanner, Recorder, PendingUploads
│   │   ├── services/           # queue.ts (offline queue), recorder.ts, location.ts, secureStore.ts
│   │   ├── navigation/
│   │   └── utils/
│   └── ...
├── web_and_backend/
│   ├── wsgi.py                 # entry (FLASK_APP)
│   ├── .flaskenv
│   ├── requirements.txt
│   ├── .env.example
│   ├── shoptracker/
│   │   ├── __init__.py         # create_app()
│   │   ├── config.py
│   │   ├── extensions.py       # db, migrate, csrf, limiter
│   │   ├── models.py
│   │   ├── cli.py              # create-admin, cleanup-recordings, seed-demo
│   │   ├── services/           # visits.py (rules/flags), geo.py, qr.py, imports.py, tokens.py, timeutil.py
│   │   ├── api/                # blueprint: /api/...
│   │   ├── admin/              # blueprint: HTML pages
│   │   ├── templates/          # base.html + pages
│   │   └── static/             # small local CSS (no CDN)
│   ├── migrations/
│   └── tests/
└── storage/                    # gitignored
    ├── db/shop_tracker.db
    ├── recordings/
    └── qr/
```

## 3. System diagram

```
React Native app (app/)  ──HTTP/JSON + multipart──▶  Flask (web_and_backend/)
 - login / reset flow                                 - /api/*  (mobile)
 - QR scan                                            - HTML admin pages
 - 30s recorder + offline queue                       - services: rules, geo, qr, import
                                                           │               │
                                                           ▼               ▼
                                                   storage/db (SQLite)   storage/recordings, qr
```

## 4. Configuration (`.env`)

```
SECRET_KEY=change-me
TIMEZONE=Asia/Dhaka
MAX_AUDIO_MB=2
GPS_RADIUS_DEFAULT_M=150
TOKEN_EXPIRY_DAYS=30
RESET_WINDOW_HOURS=24
DUPLICATE_WINDOW_MINUTES=5
RETENTION_DAYS=30
```
Paths use `pathlib.Path` relative to the project root. Storage folders are created on startup.

## 5. Data model (SQLite)

All timestamps are stored as **UTC ISO-8601 text**; convert to `TIMEZONE` only for display.

### `admins`
`id` PK, `email` UNIQUE NOT NULL, `password_hash` NOT NULL, `status` NOT NULL DEFAULT `'pending'` (`pending|approved|rejected`), `is_primary` INTEGER DEFAULT 0, `is_active` INTEGER DEFAULT 1, `approved_at` NULL, `approved_by` INTEGER NULL FK `admins(id)`, `created_at` NOT NULL

Rules:
- The first admin ever created (via `/register` or `flask create-admin`) gets `status='approved'`, `is_primary=1`. Creation of the first admin must be race-safe (do it inside one transaction and re-check the admin count).
- Later `/register` sign-ups get `status='pending'`, `is_primary=0`.
- Admin login succeeds only if `status='approved'` AND `is_active=1`. Every admin request re-checks this, so deactivating an admin takes effect immediately.
- Only one row may have `is_primary=1` (enforce with a partial unique index or a check in code).
- The primary admin cannot be rejected, deactivated, or demoted through the UI.

### `employees`
`id` PK, `name` NOT NULL, `phone`, `password_hash` NOT NULL, `extra_info`, `is_active` DEFAULT 1, `token_version` INTEGER DEFAULT 0, `created_at` NOT NULL

### `password_reset_requests`
`id` PK, `employee_id` FK NOT NULL, `token_hash` NOT NULL (SHA-256 of the one-time reset token), `status` NOT NULL DEFAULT `'pending'` (`pending|approved|rejected|used`), `requested_at` NOT NULL, `reviewed_at`, `expires_at` NOT NULL (requested_at + 24h)
Status shown to the app is `expired` when `expires_at` has passed and the status is not `used`.

### `dsr_reports`
`employee_id`, `cash_in`, `cash_out`, `kyc_today`, `kyc_till_date`, `today_agent_hit`, `retail_merchant_till_date`, `today_txn_target`, `today_txn_achieved`, and `submitted_at`.

### `shops`
`id` PK, `shop_name` NOT NULL, `location` NOT NULL, `manager_name`, `manager_phone`, `manager_details`, `lat` REAL NULL, `lng` REAL NULL, `radius_m` INTEGER NULL, `qr_token` UNIQUE NOT NULL, `is_active` DEFAULT 1, `created_at` NOT NULL

### `visits`
| Column | Notes |
|---|---|
| `id` | PK |
| `client_visit_id` | TEXT UNIQUE NOT NULL (UUID from app; idempotency key) |
| `shop_id` | FK NOT NULL |
| `employee_id` | FK NOT NULL |
| `audio_filename` | TEXT **NULLABLE** (`<visit_id>_<random>.m4a`) |
| `audio_deleted_at` | TEXT NULL |
| `duration_seconds` | INTEGER NOT NULL |
| `gps_lat`, `gps_lng` | REAL NULL |
| `gps_distance_m` | REAL NULL |
| `flags` | TEXT, comma list: `no_gps,outside_radius,duplicate_window,clock_skew` |
| `recorded_at_client` | TEXT NULL (UTC) |
| `received_at` | TEXT NOT NULL (server UTC) |
| `visit_time` | TEXT NOT NULL (UTC; see rule below) |
| `day_of_week` | TEXT NOT NULL (derived from `visit_time` in TIMEZONE) |

Indexes: `visit_time`, `shop_id`, `employee_id`, unique `client_visit_id`.
`visit_time` = `recorded_at_client` if present, not in the future (allow 5 min skew), and within the last 7 days; otherwise `received_at` (and flag `clock_skew` if the client value was rejected).

### `pending_imports` (server-side JSON import preview)
`id`, `admin_id`, `payload_json`, `created_at`. Deleted after confirm or after 1 hour.

## 6. Mobile API (`/api/...`)

Errors always use `{"error": {"code": "...", "message": "..."}}`. All routes except login, forgot-password, reset-status, reset-password, and health require `Authorization: Bearer <token>`.

| Method + path | Request | Response |
|---|---|---|
| `GET /api/health` | none | `{"ok": true}` |
| `POST /api/auth/login` | `{dsr_number, password}` | `{token, employee:{id,name,phone}}` |
| `GET /api/me` | none | employee info (also validates token) |
| `POST /api/auth/forgot-password` | `{dsr_number}` | Generic 200 always. If the account exists: creates a pending request and returns `{reset_token}`; otherwise returns a random-looking dummy token so responses are indistinguishable |
| `POST /api/auth/reset-status` | `{reset_token}` | `{status: pending|approved|rejected|used|expired}` |
| `POST /api/auth/reset-password` | `{reset_token, new_password}` | Only if approved and unexpired. Marks `used`, increments `token_version`, returns 200; the app returns to Login |
| `POST /api/qr/verify` | `{qr_token}` (app strips the `SHOPTRACK:` prefix) | `{shop_id, shop_name, location, manager_name}`; 404 if unknown or inactive |
| `POST /api/visits` | multipart: `qr_token`, `client_visit_id`, `duration_seconds`, `recorded_at_client?`, `gps_lat?`, `gps_lng?`, `audio` | 201 with visit summary (200 with the existing visit if `client_visit_id` already exists). **`shop_id` is not accepted.** |
| `GET /api/visits/mine?limit=5` | none | the employee's recent visits |

Password rules: minimum 8 characters.

### Visit processing pipeline (`services/visits.py`)
1. Authenticate, check active + token_version.
2. If `client_visit_id` exists, return the existing visit.
3. Resolve shop by `qr_token`; must be active.
4. Validate audio (extension/mimetype, size, duration 3 to 31 s).
5. Compute `visit_time`, `day_of_week`.
6. Compute GPS distance (Haversine) and flags.
7. Check the duplicate window (same employee + shop within 5 min).
8. Save the file with a random name, insert the row, commit. If the DB insert fails, delete the file.
9. Return 201.

## 7. Admin web routes (server-rendered Jinja2)

| Route | Purpose |
|---|---|
| `GET/POST /register` | If zero admins exist: creates the first admin (approved, primary) and logs them in. Otherwise: creates a **pending** admin request with a generic confirmation message. Rate limited. |
| `GET /admins` | Primary admin only (403 otherwise): list admins and pending requests |
| `POST /admins/<id>/approve`, `POST /admins/<id>/reject` | Primary admin only: approve or reject a pending admin |
| `POST /admins/<id>/toggle` | Primary admin only: activate / deactivate a non-primary admin |
| `GET/POST /login`, `POST /logout` | Admin auth |
| `GET /` | Dashboard with "shops not visited this week" and, for the primary admin, a pending admin requests badge |
| `GET /visits` | Filterable, paginated visit log |
| `GET /recordings/<filename>` | Admin-only audio via `send_from_directory` |
| `GET /shops`, `POST /shops` | List / create |
| `GET /shops/<id>`, `POST /shops/<id>` | Detail / edit |
| `POST /shops/<id>/toggle` | Activate / deactivate |
| `POST /shops/<id>/regenerate-qr` | New token (with confirm step) |
| `GET /shops/<id>/qr` | QR PNG with shop name |
| `GET /shops/qr-print` | A4 print grid of all active shops |
| `GET/POST /shops/import-json`, `POST /shops/import-json/confirm` | Two-step import |
| `GET /employees`, `POST /employees`, `POST /employees/<id>` , `POST /employees/<id>/toggle`, `POST /employees/<id>/reset-password` | Employee management |
| `GET /password-resets`, `POST /password-resets/<id>/approve`, `POST /password-resets/<id>/reject` | Reset queue |
| `GET/POST /settings` | Change own password |

All POST forms use CSRF tokens. Templates extend a single `base.html`. CSS is local and minimal (no CDN, so it works offline).

## 8. CLI commands (`flask ...`)

- `flask create-admin`: prompts for email and password and creates an **approved** admin. It becomes the primary admin if no primary exists yet. Recovery path if the primary admin loses access.
- `flask cleanup-recordings --days 30`: deletes old audio, sets `audio_filename=NULL` and `audio_deleted_at`, keeps the rows.
- `flask seed-demo`: creates 3 employees (password `Demo@1234`), 10 shops with GPS, and a few sample visits.
- Standard `flask db upgrade` for migrations.

Cron example (documented in README):
```
0 3 * * * cd /path/to/web_and_backend && /path/to/venv/bin/flask cleanup-recordings --days 30
```

## 9. Mobile app architecture

### Screens
Login, ForgotPassword (request, status, set new password), Home (Scan button + last 5 submissions + sync status), Scanner, Recorder, PendingUploads.

### Libraries (use unless a blocker appears)
- `react-native-vision-camera` (code scanner) for QR
- `react-native-audio-recorder-player` (AAC, `.m4a`, mono, about 64 kbps)
- `react-native-geolocation-service` for GPS
- `@react-native-community/netinfo` for connectivity
- `react-native-keychain` for token storage
- `react-native-fs` + `@react-native-async-storage/async-storage` for the offline queue
- `@react-navigation/native` (+ native-stack), `axios`, `uuid` (with `react-native-get-random-values`)

### Offline queue (`services/queue.ts`)
- Queue item: `{client_visit_id, qr_token, audio_path, duration_seconds, recorded_at_client, gps_lat?, gps_lng?, status, attempts, last_error}`.
- Submit flow: write item to queue, then try to upload. On success, delete the item and the local file. On network error, keep it and retry on NetInfo change, app foreground, and a timer with exponential backoff. On a 4xx validation error (not 401), mark as `failed` and show it on Pending Uploads with the reason and a Discard button. On 401, stop, route to Login, **keep items**.
- Only one upload worker runs at a time.

### Config
`src/config.ts` exports `API_BASE_URL`, configured for the hosted backend at `https://muk-rdh.duckdns.org`. Android debug builds can use a local HTTP backend during development; release builds use HTTPS.

## 10. Testing (pytest)

Must cover: first-admin register (approved + primary), second-admin register stays pending and cannot log in, pending/rejected/inactive admin login blocked, only the primary admin can approve/reject/toggle admins (403 for others), primary admin cannot be deactivated or rejected, first-admin creation is race-safe, duplicate-email register gives the generic message, auth failures, inactive employee, token_version invalidation, reset-token flow (pending, approved, expired, reused), generic forgot-password response, idempotent `client_visit_id`, audio validation (type, size, duration), GPS flags, duplicate window, clock-skew handling, timezone day-of-week near midnight, inactive shop rejection, `shop_id` rejected, JSON import preview and atomic confirm, missed-shops query, and retention cleanup.

## 11. Development networking

- Admin in the PC browser: `http://localhost:5000`.
- Real Android phone over USB: `adb reverse tcp:5000 tcp:5000` so the phone reaches the PC backend at `localhost:5000`.
- Flask runs with `--host 0.0.0.0 --port 5000` (also lets you use Wi-Fi as a fallback).
- Full steps are in `RUNNING.md`.
