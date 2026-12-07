# Shop Visit Tracker

> A production-minded field-sales platform for managing DSRs, shops, QR visits, voice notes, GPS validation, and offline synchronization.

Shop Visit Tracker combines a lightweight Flask admin portal with a React Native mobile app. Admins manage DSR accounts and shops, print QR codes, review visits, approve password resets, and monitor weekly coverage. DSRs sign in with their **DSR number**, scan shop QR codes, record visits, and upload them reliably—even when connectivity is unavailable.

## ✨ Highlights

### Admin portal

- Primary-admin approval workflow for additional admin accounts
- DSR management using **DSR number + password** — no DSR email required
- Shop and agent management with QR generation and printable QR sheets
- CSV import for DSRs and agents with preview, validation, duplicate detection, and atomic confirmation
- Dashboard metrics, missed-shop tracking, visit filters, GPS flags, and audio playback
- Admin-approved DSR password reset flow
- Configurable recording retention cleanup
- Secure sessions, CSRF protection, rate limiting, signed mobile tokens, and password hashing

### Mobile app

- React Native CLI app for Android, with iOS project support
- DSR-number authentication
- QR scanning with `SHOPTRACK:<token>` validation
- 3–30 second `.m4a` visit recordings
- Best-effort GPS capture and geofence checks
- Offline-first upload queue with automatic retry
- Pending upload monitoring and daily DSR reports
- Secure token storage using Android Keystore / iOS Keychain

## 🧱 Architecture

```text
shop-tracker/
├── web_and_backend/        Flask app, API, models, migrations, templates
│   ├── shoptracker/
│   ├── migrations/
│   └── tests/
├── app/                     React Native TypeScript mobile app
│   ├── src/api/
│   ├── src/screens/
│   └── android/ and ios/
├── storage/                 Local SQLite database and recordings (ignored)
├── dsrs.csv                 Example DSR/agent import file
├── start.sh                 Local development launcher
└── RUNNING.md               Detailed phone and USB setup guide
```

## 🚀 Quick start

### Requirements

- Python 3.11+
- Node.js 18 or 20 LTS
- JDK 17
- Android Studio, Android SDK, and `adb` for Android development
- macOS + Xcode + CocoaPods for iOS builds

### Backend

```bash
cd web_and_backend
python -m venv venv

# macOS/Linux
source venv/bin/activate

# Windows
# venv\Scripts\activate

pip install -r requirements.txt
cp .env.example .env       # Windows: copy .env.example .env
flask db upgrade
flask run --host 0.0.0.0 --port 5000
```

Open **http://localhost:5000/register** to create the first primary admin, or create one from the terminal:

```bash
flask create-admin
```

Optional demo data:

```bash
flask seed-demo
```

### Mobile app

```bash
cd app
npm install

# In a separate terminal
npx react-native start

# In another terminal, with an Android device/emulator available
npx react-native run-android
```

For a physical Android phone connected by USB:

```bash
adb reverse tcp:5000 tcp:5000
adb reverse tcp:8081 tcp:8081
```

For complete Windows, Android, Wi-Fi, emulator, and troubleshooting instructions, see **[RUNNING.md](RUNNING.md)**.

The combined launcher can prepare the backend and Metro:

```bash
./start.sh
./start.sh --no-android
```

## ⚙️ Configuration

Copy `web_and_backend/.env.example` to `web_and_backend/.env` and set a strong production secret.

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Flask sessions and signed mobile tokens |
| `TIMEZONE` | Display and weekly reporting timezone; default `Asia/Dhaka` |
| `MAX_AUDIO_MB` | Maximum accepted recording size |
| `GPS_RADIUS_DEFAULT_M` | Default shop geofence radius |
| `TOKEN_EXPIRY_DAYS` | Mobile token lifetime |
| `RESET_WINDOW_HOURS` | Password-reset request validity |
| `DUPLICATE_WINDOW_MINUTES` | Duplicate visit detection window |
| `RETENTION_DAYS` | Default audio retention period |
| `SESSION_COOKIE_SECURE` | Set to `1` when serving behind HTTPS |

## 🔐 Mobile API essentials

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/auth/login` | DSR number and password login |
| `GET` | `/api/me` | Current DSR profile |
| `POST` | `/api/auth/forgot-password` | Start DSR-number reset request |
| `POST` | `/api/auth/reset-status` | Check reset approval status |
| `POST` | `/api/auth/reset-password` | Set a new password |
| `POST` | `/api/qr/verify` | Validate a shop QR token |
| `POST` | `/api/visits` | Submit a visit and recording |
| `GET` | `/api/visits/mine` | Recent visits for the signed-in DSR |
| `POST` | `/api/dsr/reports` | Submit a daily DSR report |

## 🧪 Testing

Backend tests:

```bash
cd web_and_backend
pytest -q
```

Mobile checks:

```bash
cd app
npx tsc --noEmit
npm run lint
npm test -- --runInBand
```

## 🧹 Maintenance

Delete recordings older than the configured retention period while keeping visit metadata:

```bash
cd web_and_backend
flask cleanup-recordings --days 30
```

Run this command daily through cron or the Windows Task Scheduler in production.

## 📦 Repository hygiene

The repository intentionally excludes local secrets, SQLite data, recordings, virtual environments, Node dependencies, Gradle outputs, Python bytecode, and test caches. Install dependencies locally using the commands above instead of committing generated directories.

## 📚 Further documentation

- **[RUNNING.md](RUNNING.md)** — detailed local, USB, Wi-Fi, emulator, and troubleshooting guide
- **[architecture.md](architecture.md)** — data model and system design
- **[feature.md](feature.md)** — functional requirements and behavior

## License

No license has been selected yet. Add a `LICENSE` file before distributing the project publicly.
