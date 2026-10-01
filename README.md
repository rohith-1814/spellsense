# SpellSense AI

Full-stack AI spelling and grammar correction tool with private accounts, per-user
settings, personal word fixes, and optional correction history.

## Stack
- Next.js + React + TypeScript
- Python + FastAPI
- OpenAI Responses API
- SQLite personalization

## Run backend
```bash
cd backend
python -m venv venv
# Windows: venv\Scripts\activate
# macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
# copy .env.example .env
uvicorn app.main:app --reload --port 8000
```

Put your API key in `backend/.env`:
```env
OPENAI_API_KEY=your_key_here
OPENAI_MODEL=gpt-5-mini
DATABASE_PATH=./spellsense.db
FRONTEND_ORIGIN=http://localhost:3000
```

## Run frontend
```bash
cd frontend
npm install
# copy .env.local.example .env.local
npm run dev
```

Open http://localhost:3000

## Accounts, settings, and data

Create an account from the web app using an email address and a password of at
least 12 characters. API requests require the account's bearer session token;
user IDs are never accepted as authorization. Settings and personal word fixes
are private to the signed-in account.

The writing desk includes bundled Inter, Roboto, Lora, and JetBrains Mono
typefaces. Choose a font from the editor toolbar; the preference is saved in
that browser and affects the editor display only.

SpellSense uses a custom SVG wordmark that combines an open writing stroke and a
check mark. It is rendered directly by the app without an external image or
icon service.

### Review a document

In the writing desk, choose a `.txt`, `.md`, `.docx`, or searchable `.pdf` file
or drop it into the document area to load its text into the editor for the usual
spelling and grammar review. Choose **Find errors** to run a review immediately.
Click a listed issue or use **Previous** and **Next** to locate and highlight it
in the editor; choose **Apply fix** or click its underline to change the text.
Files are read in the browser and are not stored or uploaded as files; extracted
text is sent to the configured correction server just like text typed into the
editor. Files are limited to 5 MB and extracted text to 10,000 characters.
Scanned/image-only PDFs need OCR before review. When analysis is complete, you
can download the corrected text as a `.txt` file; the original file is not
modified.

Correction history is off by default. Text submitted for analysis is sent to the
configured correction engine, but is not written to history unless **Save
correction history** is enabled. The workspace also provides undo for applied
changes, correction feedback, data export, history deletion, account email and
password changes, and permanent account deletion.

Personal word fixes are stored in SQLite and applied before normal analysis.
Matching ignores letter case, preserves all-uppercase and title-case input,
and respects word boundaries. Remove a saved fix in the writing desk sidebar.

Useful authenticated endpoints include `/api/auth/register`,
`/api/auth/login`, `/api/auth/settings`, `/api/auth/export`,
`/api/auth/history`, `/api/auth/account`, `/api/custom-corrections`,
`/api/analytics/me`, and `/api/feedback/incorrect-suggestion`.

## Mobile

The native mobile sources are in [`mobile/android`](./mobile/android) and
[`mobile/ios`](./mobile/ios).

### Android: live corrections in editable fields

Open `mobile/android` in Android Studio with JDK 17 and Android SDK 35 installed.
Use Gradle 8.9 or newer to sync the project. Configure the API URL, sign in or
create an account in the app, then use **Test connection**. Choose **Enable live
corrections** and explicitly enable the SpellSense accessibility service in
Android Settings. The service fetches the signed-in account's correction
settings and uses the bearer session for authenticated requests. It checks
supported editable fields near the cursor, preserving unrelated text when
applying a correction. High-confidence spelling fixes can be applied
automatically; grammar and word-choice changes are suggestions that require
confirmation. Password fields are excluded. The service does not take
screenshots or inspect non-editable screen content.

Android support depends on each app exposing editable text to accessibility
services and allowing text updates. Some apps or fields do not; SpellSense
cannot promise compatibility with every app. Cleartext HTTP is permitted only
for the Android emulator host (`10.0.2.2`); configure an HTTPS API URL for a
physical device or deployment.

For the Android emulator, start the backend so the emulator can reach it:

```powershell
cd backend
.\venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

The default mobile API URL is `http://10.0.2.2:8000/api`.

### iPhone: custom keyboard

iOS does not allow apps to monitor text in other apps' screens. The iOS source
is a custom keyboard extension. On a Mac with Xcode and XcodeGen installed, run
`xcodegen generate` from `mobile/ios` and open `SpellSense.xcodeproj`. Set the
App Group capability (`group.com.spellsense.ai`) for both targets and configure
the matching signing team, then install both the host app and keyboard extension
on an iPhone. Enter the HTTPS API URL and sign in from the host app. Enable the
keyboard in **Settings → General → Keyboard → Keyboards → Add New Keyboard**.
Grant **Allow Full Access** to let the keyboard contact the configured
correction server. The keyboard checks only the limited text context provided
by iOS near the cursor; it cannot read the rest of the screen. Secure fields
and some apps disable third-party keyboards, so support in every app is not
guaranteed.

### Correction and privacy behavior

High-confidence spelling corrections are applied automatically according to
the account settings. Grammar and meaning-sensitive changes remain suggestions
that require a tap. The native clients send the current editable-field context
to the configured backend. Voice/audio correction and background screen capture
are not included.

## Deployment and security notes

- To deploy on Render, push this project to a Git provider, then create a
  **Blueprint** in Render from that repository. Render reads [`render.yaml`](./render.yaml)
  and creates the FastAPI and Next.js services. Enter your `OPENAI_API_KEY`
  when prompted; do not put it in the repository. The frontend API URL and
  backend CORS origin are linked to the other service automatically.
- The Blueprint uses paid Starter web services and a 1 GB persistent disk for
  SQLite. Review Render's current pricing before creating the Blueprint. Keep
  the disk mounted at `/var/data`; without persistent storage, accounts and
  settings can be lost when the service is replaced. Back up the database
  separately before relying on it for production data.
- After deployment, verify the API service's `/health` endpoint returns
  `"status": "ok"`, then open the frontend service URL and register a test
  account. Set the same deployed API URL ending in `/api` in the Android and
  iOS clients when configuring mobile access. The OpenAI key is optional for
  basic fallback checks, but AI-powered correction requires a valid key.
- Keep `OPENAI_API_KEY` in a local environment file or secret manager. Never
  commit keys or ship a provider key in the frontend/mobile apps.
- Use HTTPS for every deployed API and configure `FRONTEND_ORIGIN` to the exact
  web-app origin. The mobile clients require HTTPS except Android's emulator
  loopback URL.
- The web app keeps its bearer token in tab-scoped `sessionStorage`; protect the
  frontend against XSS and use a hardened deployment. Native prototypes persist
  their bearer session locally on-device. Treat devices as private and sign out
  when finished.
- The included API request throttling is in-memory and per process. Put a
  production reverse proxy/WAF and shared rate limiting in front of multiple
  workers; enforce request body limits there as well. Configure backups,
  monitoring, and database access controls before handling real user data.
- Native builds require their target platforms (Android Studio/SDK or macOS with
  Xcode). They have not been device-tested as part of the web/backend test run.
