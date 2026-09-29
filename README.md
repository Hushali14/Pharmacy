# NeuroVista AI v2.0
**Clinician-Led Digital Health Platform for Eye Care — All Ages**
Dr. Trupti Kadam Lambat — NeuroVista Eye Care

---

## 👩‍⚕️ For the Doctor (no technical setup needed)

Two files sit in this same folder — just **double-click** the one you need:

- **`Start_Doctor_Panel.bat`** → opens your patient list, records, and the exam tool
- **`Start_Patient_App.bat`** → opens the app patients use to register themselves

A black window will open and stay open the whole time you're using the app — that's normal,
it's just running the server in the background. **Don't close it** until you're done; closing
it shuts the app down. Your browser will open on its own after a few seconds.

The very first time you run either one, it may take a minute or two to set itself up — after
that, it starts in a few seconds.

Both the Doctor Panel and the exam screen have a 🌙 / ☀️ button in the top corner to switch
between dark and light mode — whichever is easier on your eyes.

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
# Edit .env → add your GROQ_API_KEY from console.groq.com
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
4. Go to **Environment** tab → fill in: `GROQ_API_KEY`, `ADMIN_USERNAME`,
   `ADMIN_PASSWORD`, and (optionally) `GMAIL_USER` / `GMAIL_APP_PASSWORD`
5. Pick an instance with **at least 1GB RAM** if you'll use the Papilledema
   AI screening feature (TensorFlow needs the headroom) — 512MB is fine if
   you're only using the patient chat + admin records, no AI screening
6. Click **Deploy**

### Step 3 — Done!
Your app runs at: `https://neurovista-ai.onrender.com`

- **Share this link with patients** — it opens straight into registration/booking.
- **Only tell the doctor** to go to `.../admin.html` (records/dashboard),
  `.../exam.html` (voice exam tool), `.../papilledema.html` (AI screening).
  These pages are password-gated, so this single deployment safely serves
  both a public patient app and a private admin panel — nobody else has
  the login or needs to know those URLs exist.

> **Note:** Render's free tier sleeps after 15min inactivity — first load
> takes ~30s to wake up. A paid plan avoids this if that matters for patients.

---

## 🔐 Security
- Groq API key never leaves the server
- SQLite stored on Render's persistent disk (set up automatically by `render.yaml`)
- Passwords hashed with PBKDF2-SHA256 (patient accounts); admin gated by a separate password
- CORS: open for now (tighten to your actual domain in production if desired)

---

## 📱 Mobile Features
- Responsive mobile-first design
- Works on iOS Safari + Android Chrome
- Voice input (Chrome/Edge required for SpeechRecognition)
- Bottom sheet for patient info + uploads on mobile
- `viewport-fit=cover` for safe area on notched phones
