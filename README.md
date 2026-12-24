# All-in-One AI Assistant

FastAPI and React app. Step 1 includes chat, saved chat history, dark/light mode,
request limiting, and friendly API errors.

## Folder structure

```text
backend/
  app/
    config.py
    database.py
    main.py
    owner_password.py
  requirements.txt
  tests/
frontend/
  src/
    App.jsx
    main.jsx
    styles.css
  index.html
  package.json
.env.example
Dockerfile
render.yaml
```

## Step 1 chalane ka tarika

### One-click local launch

Double-click `start-rude-ai.cmd`. It starts the backend and frontend on this
computer and opens the app in your browser. On first use, it installs missing
project dependencies and copies `.env.example` to `.env` if needed. Add your
private `GEMINI_API_KEY` and an `ADMIN_PASSWORD_HASH` to `.env`; restart the
backend window after changing these values. The launcher binds to `127.0.0.1`
and does not publish the app to the internet.

Terminal 1 - Gemini key aur backend:

```powershell
Set-Location "C:\path\to\rude-ai"
Copy-Item .env.example .env
# .env mein apni Gemini API key daalein
Set-Location backend
py -m pip install -r requirements.txt
py -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Terminal 2 - React frontend:

```powershell
Set-Location "C:\path\to\rude-ai\frontend"
$env:Path="C:\Program Files\nodejs;" + $env:Path
npm.cmd install
npm.cmd run dev
```

Browser mein `http://localhost:5173` kholein. Backend health check
`http://127.0.0.1:8000/api/health` par verify kar sakte hain.

## RUDE AI branding aur mobile installation

- App splash screen: "RUDE AI" aur "Made by Rudra Pratap Singh"
- Theme color: purple/blue with dark and light modes
- App icon: `frontend/public/rude-ai.svg`
- PWA manifest: `frontend/public/manifest.webmanifest`
- Chrome/Edge on Android mein browser menu se "Add to Home screen" use karein
- iPhone Safari mein Share -> "Add to Home Screen" use karein

Google Play aur Apple App Store par publish karne ke liye developer accounts,
store privacy details, signed native build, screenshots aur store review ki
zaroorat hoti hai. Is workspace ka PWA Play Store wrapper/Apple packaging ke
liye base taiyar karta hai, par store listing publish nahi karta.

## Security notes

- API sessions use a signed, HttpOnly, SameSite cookie; client-supplied device IDs
  are not accepted as identity.
- Conversations are scoped to the browser session. Existing unowned chats stay
  inaccessible after the ownership migration.
- Origins are allow-listed; API traffic is rate-limited per session and IP.
- Uploads are size-limited and checked against file signatures; file contents
  are not saved to the app database.
- Paid plans remain disabled until a payment provider webhook can verify payment.
- Owner controls verify a scrypt password hash from the backend-only
  `ADMIN_PASSWORD_HASH` environment secret. They can change the Gemini model,
  shared instructions and default response language; provider keys stay server-only.
- Chat can auto-detect the user's language or accept a requested answer language.
- For production, set `APP_ENV=production`, a fresh random `AUTH_SECRET_KEY`
  (at least 32 characters), `MONGODB_URI`, a valid `ADMIN_PASSWORD_HASH`, and a
  HTTPS public origin. Keep secrets in the hosting provider's environment
  settings; never commit `.env` or use the example secret in production.
- Local development stores a generated signing secret in the ignored
  `backend/app/.auth-secret` file if the example placeholder is left unchanged.
  Keep this file private; deleting it invalidates browser sessions.

Generate a production secret locally without sharing it:

```powershell
py -c "import secrets; print(secrets.token_urlsafe(48))"
```

For owner controls, generate a password hash locally by running
`py -m backend.app.owner_password` from the project root. Enter and confirm a
unique password of at least 20 characters when prompted. Copy the printed
`ADMIN_PASSWORD_HASH=...` line into the private `.env`. The password is read
without echoing and is never stored as plaintext; the backend verifies it with
scrypt. Remove any old plaintext `ADMIN_PASSWORD` entry. Do not put the raw
password or hash in frontend code, screenshots, source control, or chat.
Production requires a valid hash. The language setting asks Gemini to respond
in the chosen language; exact fluency depends on the selected Gemini model.

Local development uses SQLite. Production requires MongoDB and stores
conversations, settings, subscriptions, and shared rate-limit state there. The
existing local SQLite database is not uploaded or migrated automatically.

This is a hardened development baseline, not a security certification. Before
public launch, add real user login/recovery, a payment provider with signed
webhooks, managed secrets, backups, and monitoring.

Owner setup:

1. From the project root, run `py -m backend.app.owner_password`.
2. Enter and confirm a unique 20+ character password at the hidden prompts.
3. Copy the printed `ADMIN_PASSWORD_HASH=...` line into the private `.env`.
4. Restart the backend, open **Owner controls**, and enter the original password.
5. Change the Gemini model, default language, shared instructions, and individual
   agent/tool instructions there. Never put provider API keys in the owner panel.

For phone/tablet/laptop access, publish the frontend and API behind HTTPS using
one trusted site and a shared persistent database. The current development
servers bind to `127.0.0.1` and are intentionally not exposed to your network.
Do not expose Vite or Uvicorn development servers directly to the internet.
PWA installation works through the browser on supported devices; Play Store and
App Store distribution still require native packaging and separate store review.

## Free public test deployment

The repository includes a Render Blueprint and Dockerfile for a single,
same-origin HTTPS web service. The blueprint requests the free web-service
plan; do not select a paid plan. A free Render service may sleep when idle and
have cold-start delays. Chat data persists in MongoDB rather than the
container's temporary filesystem.

1. Create a free MongoDB Atlas M0 cluster. Create a dedicated database user
   with access only to the `rude_ai` database. Atlas connection strings are
   credentials: do not paste the URI in chat or commit it.
2. For Render free services without fixed outbound IPs, Atlas may require an
   IP access entry of `0.0.0.0/0`. Use a unique strong database password,
   TLS-enabled Atlas connection string, and least-privilege database user.
   This permits network reachability from any IP, so keep the database
   credentials private and review Atlas access logs.
3. Sign in to Render and connect the GitHub repository containing this
   project. Choose **New Blueprint**, select the repository, and review
   `render.yaml`; verify the web service plan is **Free** before applying.
4. In Render, set the `MONGODB_URI`, `GEMINI_API_KEY`, and
   `ADMIN_PASSWORD_HASH` environment secrets. Generate the owner hash locally
   using the owner setup above. Render generates `AUTH_SECRET_KEY`.
5. Deploy and wait for `/api/health` to pass. Render provides an HTTPS
   `*.onrender.com` URL. Open it in Chrome, Edge, and mobile browsers; sign in
   to Owner controls and send a test chat.

The deployment cannot be completed until the owner creates/signs in to
GitHub, Render, MongoDB Atlas, and Google AI Studio and supplies the values
directly in those services' secret forms. No paid services are required by
the included blueprint. There is no public URL until Render completes the
deployment and the public health check succeeds.
