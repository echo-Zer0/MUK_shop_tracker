# feature.md

## 1. Overview

A shop-visit tracking system for about **100 shops** visited weekly by **field employees**, overseen by a single **Admin** through a **Flask** web portal. Employees use a **React Native (React Native CLI, not Expo)** mobile app.

Flow: the employee logs in, scans the shop's unique QR code, records a **30-second voice note**, and submits. The admin reviews date, day, time, shop and manager details, GPS flags, and the audio recording. The admin can also see which shops were **not visited this week**.

There is **no separate shop-manager login**. Manager details are stored on the shop record so the admin knows who receives and displays that shop's QR code.

## 2. Roles

### Admin (web portal)
- The **first admin** (the **primary admin**) is created through the `/register` page, which is open to the public only while **no admin exists**. Any later admin signs up on the same page but needs the **primary admin's approval** before they can log in. Email + password.
- Manages employees, shops, QR codes, visits, employee password-reset approvals, own password.
- All approved admins have equal rights, except that **only the primary admin** can approve or reject new admin requests.

### Field Employee (mobile app)
- Account created by admin. Logs in with **email + password** (email only; phone is just informational).
- Can request a password reset; it works only after admin approval.
- Scans QR, records up to 30 s, submits. Works offline with an automatic retry queue.

## 3. Admin features

### 3.1 Authentication and account
- **First admin:** `/register` creates the first admin account when **zero admins exist**. That account is automatically **approved** and marked as the **primary admin** (`is_primary`).
- **Additional admins:** once an admin exists, `/register` still works but only creates a **pending admin request** (email + password, hashed). A pending, rejected, or inactive admin **cannot log in**. The page shows a generic "Request submitted. Wait for the primary admin's approval" message, and a duplicate email gets the same message (no account enumeration).
- Registration is rate limited and CSRF protected.
- CLI `flask create-admin` creates an already-approved admin from the terminal. If no primary admin exists yet, that admin becomes the primary. This is also the recovery path if the primary admin loses access.
- Login with email + password, rate limited, CSRF protected, secure session cookie.
- Admin can change their own password (`/settings`).

### 3.1.1 Admin approvals (`/admins`, primary admin only)
- Lists all admins with email, status (`pending`, `approved`, `rejected`), active flag, requested time, and who approved them.
- **Approve** or **Reject** pending requests. Approval sets `status=approved`, `approved_at`, and `approved_by`.
- **Deactivate / reactivate** other admins. The **primary admin can never be deactivated, rejected, or demoted** through the UI.
- The dashboard shows a "Pending admin requests" badge to the primary admin.
- Non-primary admins who open `/admins` get 403.

### 3.2 Employees
- Create employee: `name`, `email` (unique), `phone`, initial `password`, `extra_info`.
- List employees, edit details, reset password manually, **deactivate / reactivate**. Never hard delete.
- Deactivated employees are rejected at login and on every API call, even with an old token.

### 3.3 Password reset approval queue
- `/password-resets` lists requests (pending first) with employee name, time requested, and status.
- Approve or Reject buttons. Approved requests are valid for **24 hours**.

### 3.4 Shops
- Create a shop: `shop_name`, `location`, `manager_name`, `manager_phone`, `manager_details`, optional `lat`, `lng`, `radius_m`.
- Edit, **deactivate / reactivate**. Never hard delete.
- Each shop has a unique non-guessable `qr_token`.
- **Regenerate QR token** button (with confirmation step). The old token stops working immediately.
- Shop detail page: info, QR image, recent visits for that shop.

### 3.5 Bulk JSON import (two-step, atomic)
Schema (array of objects):
```json
[{"shop_name":"A","location":"B","manager_name":"C","manager_phone":"01...","manager_details":"...","lat":24.37,"lng":88.6}]
```
- Required: `shop_name`, `location`. Max **500 rows**.
- **Step 1, Preview:** paste or upload JSON. Server validates everything and shows three groups: **valid**, **duplicates** (same `shop_name` + `location`, already in DB or repeated in the payload), and **invalid** (with the reason for each row). The validated payload is stored **server-side** between steps (never trusted back from the client).
- **Step 2, Confirm:** inserts all valid rows in **one transaction** and generates a QR token for each (`secrets.token_urlsafe(16)`). If anything fails, nothing is inserted.

### 3.6 QR codes
- QR content is the string `SHOPTRACK:<qr_token>`.
- `GET /shops/<id>/qr` returns a PNG with the shop name printed under the QR code.
- `GET /shops/qr-print` is a print page: all active shops in a grid, A4 print CSS, shop name under each code.

### 3.7 Dashboard (`/`)
- Cards: visits today, visits this week, active employees, flagged visits this week.
- **"Shops not visited this week"** table (week = Monday to Sunday in the configured timezone), with a link to each shop. This is a core feature.

### 3.8 Visits (`/visits`)
- Table: date, day of week, time, employee, shop (name, location), manager name, manager phone, manager details, GPS info, flag badges, inline `<audio controls>`.
- Filters: shop, employee, date range, day of week. Pagination, 50 per page.
- If GPS exists, show a "Map" link: `https://maps.google.com/?q=<lat>,<lng>`.
- If the recording was deleted by retention, show "Recording expired".
- Recordings are served only to a logged-in admin.

## 4. Field employee app features

### 4.1 Login and forgot password
- Login with email + password. Token stored securely on the device (Keychain/Keystore).
- Forgot Password flow:
  1. Enter email, request reset. The app receives a one-time `reset_token` and stores it locally.
  2. Status screen checks pending / approved / rejected / expired.
  3. When approved, the employee enters a new password. The old session is invalidated and they must log in again.
- The server never reveals whether an email exists.

### 4.2 Scan, record, submit
1. Home screen: big **Scan Shop** button and the last 5 submissions with sync status.
2. QR scanner. Only codes starting with `SHOPTRACK:` are accepted; anything else shows "Not a shop QR code".
3. On a valid scan: the app calls verify (online) to show the shop name, generates a `client_visit_id` (UUID), and captures `recorded_at_client` and GPS (10 s timeout; continue without GPS if denied or slow).
4. Recorder screen: shop name, **30 s countdown**, auto-stop at 30 s, stop early, play back, re-record, **Submit**.
5. Submit saves to a **local queue first**, then uploads. On success it is removed from the queue.

### 4.3 Offline queue
- Saves audio file + metadata locally. Retries automatically on connectivity change and app foreground, with backoff.
- Keeps the original capture time. Duplicate retries are harmless because of `client_visit_id`.
- Shows "Saved, will upload when online" and a **Pending Uploads** screen.
- On 401, the user goes to Login but **queued items are kept**.

## 5. Validation and anti-cheat rules (never block, always flag)

| Rule | Behavior |
|---|---|
| QR token invalid, shop inactive | Reject (400/404) |
| Employee inactive or token version mismatch | Reject (401) |
| Audio type not m4a / audio/mp4 | Reject |
| Audio larger than `MAX_AUDIO_MB` (default 2) | Reject |
| Duration outside 3 to 31 seconds | Reject |
| Duplicate `client_visit_id` | Return the existing visit, HTTP 200 |
| Shop has GPS but visit has none | Accept, flag `no_gps` |
| Distance beyond radius (shop `radius_m` or default 150 m) | Accept, flag `outside_radius` |
| Same employee + same shop within 5 minutes | Accept, flag `duplicate_window` |
| `recorded_at_client` in the future or older than 7 days | Ignore it, use server time, flag `clock_skew` |

`visit_time` = `recorded_at_client` if sane, else `received_at`. `day_of_week` is derived from `visit_time` in the configured timezone (default `Asia/Dhaka`).

## 6. Storage and retention
- SQLite at `storage/db/shop_tracker.db` (WAL mode, foreign keys ON).
- Recordings at `storage/recordings/` with server-generated random filenames.
- QR images rendered on demand (optional cache in `storage/qr/`).
- Retention: CLI `flask cleanup-recordings --days 30` deletes audio files older than 30 days, sets `audio_filename` to NULL and `audio_deleted_at`, and keeps the visit row. A cron line is documented in the README.

## 7. Security requirements
- Passwords hashed (werkzeug). Never logged.
- CSRF on every admin POST form. HttpOnly + SameSite=Lax session cookies.
- Rate limits on admin login, admin register, employee login, forgot-password.
- Recordings served via `send_from_directory` only to logged-in admins (no raw paths, no path traversal).
- Mobile tokens are signed and carry `employee_id` + `token_version`, with expiry (`TOKEN_EXPIRY_DAYS`).
- No secrets committed. `.env` is gitignored; `.env.example` is provided.

## 8. Out of scope for v1
Product/quantity tracking, push notifications, speech-to-text, fine-grained admin permissions (beyond the primary-admin approval rule), cloud storage. The code should make these easy to add later.

## 9. Acceptance criteria
1. A fresh clone runs the backend by following the README in under 5 minutes.
2. An employee can log in, scan a seeded QR, record 30 s, submit, and the admin sees the correct date, day, time, shop and manager info, flags, and playable audio.
3. A submission made in airplane mode uploads later with no duplicates.
4. "Shops not visited this week" is correct.
5. The app runs on a real Android phone over USB following `RUNNING.md`.
6. The first admin registers through `/register` and becomes primary. A second admin's sign-up stays pending and cannot log in until the primary admin approves it.
7. All pytest tests pass.
