# RUNNING.md: Run the project on your PC and a real phone (USB)

This guide assumes **Windows** (commands for macOS/Linux are noted). The phone is **Android** connected by USB cable. (iPhone builds need a Mac with Xcode.)

The agent that builds the project must keep this file accurate and test every command in it.

---

## 1. One-time setup on the PC

Install:
1. **Python 3.11+** (tick "Add to PATH")
2. **Node.js 18 or 20 LTS**
3. **JDK 17** (e.g. Temurin 17)
4. **Android Studio** (it installs the Android SDK and `adb`). In SDK Manager, install an Android SDK Platform (e.g. API 34) and **Platform-Tools**.
5. Set environment variables (Windows):
   - `ANDROID_HOME` = `C:\Users\<you>\AppData\Local\Android\Sdk`
   - Add to `Path`: `%ANDROID_HOME%\platform-tools`
   - `JAVA_HOME` = your JDK 17 folder
6. Verify in a new terminal: `python --version`, `node --version`, `java -version`, `adb --version`

## 2. Prepare the phone

1. Settings > About phone > tap **Build number** 7 times (turns on Developer options).
2. Settings > Developer options > turn on **USB debugging**.
3. Connect the phone by USB. On the phone, accept **"Allow USB debugging"** (tick "Always allow").
4. Set the USB mode to **File transfer** if the phone is not detected.
5. Check on the PC: `adb devices`. You should see your device listed as `device` (not `unauthorized`).

## 3. Run the backend (Terminal 1)

```bash
cd shop-tracker/web_and_backend
python -m venv venv

# Windows
venv\Scripts\activate
# macOS/Linux: source venv/bin/activate

pip install -r requirements.txt
copy .env.example .env        # macOS/Linux: cp .env.example .env
flask db upgrade
flask create-admin            # optional: creates an approved (primary) admin from the terminal; you can skip it and use /register instead
flask seed-demo               # optional: demo employees, shops, visits
flask run --host 0.0.0.0 --port 5000
```

Open the admin portal in the PC browser: **http://localhost:5000**

**Admin accounts:**
- If no admin exists yet, open **http://localhost:5000/register** and create the first admin. That account is approved automatically and becomes the **primary admin**.
- Anyone who registers after that is only a **pending request** and cannot log in. Log in as the primary admin, open **Admins**, and click **Approve**.
- If the primary admin loses access, run `flask create-admin` again (it creates an approved admin).

Demo employee login (if you ran `seed-demo`): see the output of the command (default password `Demo@1234`).

If Windows Firewall asks about Python, allow it on **Private networks**.

## 4. Run the mobile app on the phone (Terminals 2 and 3)

```bash
cd shop-tracker/app
npm install
```

**Connect the phone to the backend over USB** (do this every time you reconnect the phone):
```bash
adb reverse tcp:5000 tcp:5000     # phone's localhost:5000 -> PC backend
adb reverse tcp:8081 tcp:8081     # phone's localhost:8081 -> Metro bundler
```

Start Metro (Terminal 2):
```bash
npx react-native start
```

Build and install on the phone (Terminal 3):
```bash
npx react-native run-android
```

The first build takes several minutes. When it finishes, the app opens on the phone.

`src/config.ts` should have `API_BASE_URL = "http://localhost:5000"` (this works because of `adb reverse`).

## 5. Test the full flow

1. In the admin portal go to **Shops**, open a shop, and view its QR. Show the QR on the PC screen (or print it from `/shops/qr-print`).
2. In the app, log in as an employee, tap **Scan Shop**, scan the QR on your PC screen.
3. Record about 30 seconds, tap **Submit**.
4. Refresh **Visits** in the admin portal. You should see the time, day, shop and manager info, flags, and a playable recording.
5. **Offline test:** turn on airplane mode on the phone, submit a visit (it should say "Saved, will upload when online"), turn airplane mode off, and wait. The visit should appear in the admin portal once, with no duplicate.

Note: with USB `adb reverse`, airplane mode may also break the tunnel's data path on some phones. If so, test offline by stopping the Flask server instead, submitting, then restarting Flask.

## 6. Alternative: phone over Wi-Fi (no `adb reverse`)

1. Put the phone and PC on the **same Wi-Fi**.
2. Find the PC's IP (`ipconfig`, the IPv4 address, e.g. `192.168.0.105`).
3. Set `API_BASE_URL = "http://192.168.0.105:5000"` in `app/src/config.ts` and rebuild.
4. Make sure the firewall allows port 5000 on the private network.

## 7. Android emulator (optional)

The emulator reaches the PC at `http://10.0.2.2:5000` instead of `localhost`.

## 8. Troubleshooting

| Problem | Fix |
|---|---|
| `adb devices` shows nothing | Try another USB cable or port, set USB mode to File transfer, re-accept the debugging prompt, run `adb kill-server && adb start-server` |
| `unauthorized` | Unplug, revoke USB debugging authorizations in Developer options, reconnect and accept |
| App says "Network error" | Re-run both `adb reverse` commands; confirm Flask is running and `http://localhost:5000/api/health` opens on the PC |
| Red screen: "Unable to load script" | Run `adb reverse tcp:8081 tcp:8081` and restart Metro with `npx react-native start --reset-cache` |
| Build fails (Gradle / Java) | Confirm JDK 17, `JAVA_HOME`, and run `cd android && gradlew clean`, then rebuild |
| Camera or mic does not work | Grant the permissions in the phone's App settings; re-open the app |
| Cleartext HTTP blocked | Debug builds must allow cleartext (`usesCleartextTraffic` in the debug manifest). Release builds must use HTTPS |
| Port 5000 already in use | Change the port in both the Flask command and the `adb reverse` command, and in `config.ts` |

## 9. Daily development loop

1. Plug in the phone, run `adb devices`.
2. Run both `adb reverse` commands.
3. Start Flask (Terminal 1) and Metro (Terminal 2).
4. Edit code; the app hot-reloads. Reinstall with `npx react-native run-android` only after native changes (new libraries or permissions).

## 10. Production notes (later)

- Use Gunicorn behind Nginx with HTTPS. Never use `flask run` in production.
- Set a strong `SECRET_KEY`.
- Back up `storage/db/` and `storage/recordings/`.
- Add the cron line for `flask cleanup-recordings --days 30`.
- Build a release APK/AAB with HTTPS `API_BASE_URL`.
