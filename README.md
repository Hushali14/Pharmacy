# NeuroVista AI v2.0
**Clinician-Led Digital Health Platform for Eye Care — All Ages**
Dr. Trupti Kadam Lambat — NeuroVista Eye Care

---

## 👩‍⚕️ For the Doctor (no technical setup needed)

Three files sit in this same folder — just **double-click** the one you need:

- **`Start_Doctor_Panel.bat`** → opens your patient list, records, and the exam tool
- **`Start_Patient_App.bat`** → opens the app patients use to register themselves
- **`Start_Pharmacy_Desk.bat`** → opens the separate pharmacy staff portal

A black window will open and stay open the whole time you're using the app — that's normal,
it's just running the server in the background. **Don't close it** until you're done; closing
it shuts the app down. Your browser will open on its own after a few seconds.

The very first time you run either one, it may take a minute or two to set itself up — after
that, it starts in a few seconds.

Both the Doctor Panel and the exam screen have a 🌙 / ☀️ button in the top corner to switch
between dark and light mode — whichever is easier on your eyes.

## Separate patient and staff experiences
- **Patient website / mobile app:** open `http://localhost:8000/`. The same
  responsive patient experience is installable as a Progressive Web App on
  supported phones; it does not expose staff dashboards.
- **Doctor/admin portal:** open `http://localhost:8000/admin.html` and sign in
  with the doctor account.
- **Pharmacy portal:** open `http://localhost:8000/pharmacy.html` and sign in
  with the separate pharmacy account. The pharmacy desk is not inside the
  doctor/admin panel.

From a patient's admin record, upload JPG/PNG OCT scans to view or download them.
Uploaded OCT scans are also embedded in the generated full checkup PDF.

Set `ADMIN_USERNAME` / `ADMIN_PASSWORD` and `PHARMACY_USERNAME` /
`PHARMACY_PASSWORD` to different, strong credentials in `backend/.env` (or in
the hosting provider's environment settings). The pharmacy API has its own
login and checks its own credentials; it does not accept the doctor password.
Staff passwords are hashed into the database on initial setup. Both staff
portals support Google sign-in as well as username/password. Admin and
pharmacy Google access is restricted to the verified addresses configured by
`ADMIN_RECOVERY_EMAIL` and `PHARMACY_RECOVERY_EMAIL`. Successful patient and
staff sign-ins issue opaque, server-validated sessions that last 24 hours;
browser reloads restore the account during that window, and expired or
revoked sessions require signing in again. Passwords are never stored in
browser storage. Startup creates the additive `staff_accounts`,
`password_reset_tokens`, and `auth_sessions` tables; existing patient tables
and records are left in place.

For password recovery, configure `ADMIN_RECOVERY_EMAIL` and
`PHARMACY_RECOVERY_EMAIL` to inboxes controlled by the clinic, along with
`GMAIL_USER`, `GMAIL_APP_PASSWORD`, and the deployed `APP_PUBLIC_URL`. Patient
password recovery uses the email on the patient account; phone-only/Firebase
accounts should sign in with their original provider (phone OTP or Google).
Reset links expire after 30 minutes, are single-use, and are rate-limited.

Firebase requires both credentials, which serve different purposes:
`FIREBASE_SERVICE_ACCOUNT_JSON` is private server-side material; the
`FIREBASE_API_KEY`, `FIREBASE_AUTH_DOMAIN`, `FIREBASE_PROJECT_ID`,
`FIREBASE_STORAGE_BUCKET`, `FIREBASE_MESSAGING_SENDER_ID`, and `FIREBASE_APP_ID`
are the Firebase Console Web App SDK settings. The Web App settings are public
client identifiers, but the service-account JSON must never be committed or
shared. Enable Google and Phone providers and authorize the deployed domain in
Firebase Authentication.

### Pharmacy work areas
- **Dispense & bill:** search for the patient; check the doctor's paper
  prescription; search available stock by medicine name, strength, form,
  manufacturer, or batch; choose an in-stock, unexpired batch; enter the
  prescribed quantity and directions; review the prices and optional discount;
  then complete the sale. The app creates a dated bill, records the payment
  method, deducts the quantities and allows the bill to be printed or reprinted.
- **Medicine catalogue:** search the 275 supplied product entries from the
  clinic's product photos, price lists and EMR spreadsheets. These are
  reference entries, not stock or prescribing advice.
- **Stock room & alerts:** enter supplier, supplier invoice, batch number,
  expiry, quantity, purchase cost per unit and selling price per unit when
  medicine arrives. The app shows a purchase total, tracks stock movements,
  and highlights batches at/below their reorder level, expired, or expiring
  within 30 days. Selecting a catalogue item fills its name and available
  product details. Use the stock correction form to log a documented count
  correction or damaged units.

Medicine names at checkout come from the stock database. The stock starts
empty; add the real quantities, dates, and prices before dispensing. A medicine
does not appear as billable until a non-expired batch with stock and a selling
price has been entered. Catalogue MRP values are references from source
documents, not the selling price; enter actual current purchase/selling prices
from the supplier invoice and pack. Catalogue entries do not confirm local
availability, and formulations must be checked against the actual pack before
receiving stock. The
receipt uses the recorded selling price and any entered discount; it does not
calculate GST. The paper prescription remains the dispensing authority.

The patient, doctor, and pharmacy portals use the same app and database on the
clinic computer. To use them from separate computers, deploy the app to a
shared clinic server/database; running separate local copies will not share
patient records, stock, or bills.

---

## 📁 Structure
```
neurovista_final/
├── backend/
│   ├── main.py              ← FastAPI app (also serves frontend)
│   ├── config.py            ← Reads .env
│   ├── requirements.txt
│   ├── .env.example         ← Copy to .env
│   ├── models/
│   │   ├── database.py      ← SQLite, all 6 agent tables
│   │   ├── ai_engine.py     ← Groq API, 6 agent prompts
│   │   └── language_utils.py
│   └── routers/
│       ├── patients.py      ← /api/patients/*
│       └── files.py         ← /api/files/upload/*
│
├── frontend/
│   ├── index.html           ← Mobile-first UI with welcome screen
│   └── static/
│       ├── css/style.css
│       └── js/
│           ├── app.js       ← All 6 agent flows
│           ├── api.js       ← Backend client
│           └── voice.js     ← Web Speech API
│
├── render.yaml              ← One-click Render deployment
└── .gitignore
```

---

## 🤖 Layer 1 Agents (6 modules)
| # | Agent | Purpose |
|---|-------|---------|
| 1 | Registration Agent | Collect child + guardian details (age 0–18 enforced) |
| 2 | Consent Agent | Data, photo, research consent |
| 3 | History Collection Agent | Birth history, milestones, chief complaint |
| 4 | Symptom Checker Agent | Neuro-ophthalmic symptom screening |
| 5 | Appointment Agent | Schedule/confirm visit |
| 6 | Caregiver Education Agent | Eye health tips for parents |

---

## ⚡ Local Setup
```bash
cd backend
pip install -r requirements.txt
cp .env.example .env
# Configure unique staff credentials, recovery inboxes, Gmail app password,
# Firebase service-account JSON, and Firebase Web App SDK settings as needed.
python main.py
# Open: http://localhost:8000
```

---

## 🚀 Deploy to Render

### Step 1 — Push to GitHub
```bash
git init
git add .
git commit -m "NeuroVista AI v2.0"
git remote add origin <your-own-github-repo-url>
git push -u origin main
```
**Important:** don't commit your real `backend/.env` file — only `.env.example`
should go in the repo. Add real secrets in Render's dashboard instead (Step 2).

### Step 2 — Render setup
1. Go to **render.com** → New → **Web Service**
2. Connect your GitHub repo
3. Render auto-detects `render.yaml`
4. Go to **Environment** tab → set unique `ADMIN_USERNAME`,
   `ADMIN_PASSWORD`, `PHARMACY_USERNAME`, and `PHARMACY_PASSWORD` values.
   For email recovery, also set both staff recovery addresses, `GMAIL_USER`,
   `GMAIL_APP_PASSWORD`, and the public `APP_PUBLIC_URL`. For Firebase, set
   `FIREBASE_SERVICE_ACCOUNT_JSON` and all six Firebase Web App SDK settings.
   `GROQ_API_KEY` is optional for the AI fallback behavior.
5. Pick an instance with **at least 1GB RAM** if you'll use the Papilledema
   AI screening feature (TensorFlow needs the headroom) — 512MB is fine if
   you're only using the patient chat + admin records, no AI screening
6. Click **Deploy**

### Step 3 — Done!
Your app runs at: `https://neurovista-ai.onrender.com`

- **Share this link with patients** — it opens straight into registration/booking.
- The doctor uses `.../admin.html` (records/dashboard),
  `.../exam.html` (voice exam tool), and `.../papilledema.html` (AI screening).
- Authorized pharmacy staff use `.../pharmacy.html`; it has its own credentials
  and is not linked from the doctor/admin panel.
- The public patient website and installable PWA stay separate from both
  password-protected staff portals.

> **Note:** Render's free tier sleeps after 15min inactivity — first load
> takes ~30s to wake up. A paid plan avoids this if that matters for patients.

---

## 🔐 Security
- Groq API key never leaves the server
- SQLite stored on Render's persistent disk (set up automatically by `render.yaml`)
- Patient accounts use PBKDF2-SHA256; doctor and pharmacy portals have
  independent, required environment-configured credentials with no built-in
  default passwords
- CORS: open for now (tighten to your actual domain in production if desired)

---

## 📱 Mobile Features
- Responsive mobile-first design
- Works on iOS Safari + Android Chrome
- Voice input (Chrome/Edge required for SpeechRecognition)
- Bottom sheet for patient info + uploads on mobile
- `viewport-fit=cover` for safe area on notched phones
