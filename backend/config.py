import os
from dotenv import load_dotenv
load_dotenv()

GROQ_API_KEY   = os.getenv("GROQ_API_KEY", "***REMOVED***")
DATABASE_URL   = os.getenv("DATABASE_URL")
DB_NAME        = os.getenv("DB_NAME", "neurovista.db")
UPLOAD_FOLDER  = os.getenv("UPLOAD_FOLDER", "uploads")
PORT           = int(os.getenv("PORT", 8000))
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "Trupti11")
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "doctor")
GMAIL_USER          = os.getenv("GMAIL_USER", "")


GMAIL_APP_PASSWORD  = os.getenv("GMAIL_APP_PASSWORD", "")

# Firebase Authentication — used only to verify Google Sign-In / Phone OTP
# identity tokens issued client-side by the Firebase JS SDK. Patient data
# itself never leaves this backend/SQLite — Firebase's only job is proving
# "this really is the phone number / Google account it claims to be."
# Paste the full service-account JSON (Firebase Console → Project Settings
# → Service Accounts → Generate new private key) as a single-line string
# into this env var.
FIREBASE_SERVICE_ACCOUNT_JSON = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON", "")

if not GROQ_API_KEY:
    print("⚠️  GROQ_API_KEY not set — AI will use fallback responses")
if not ADMIN_PASSWORD:
    print("⚠️  ADMIN_PASSWORD not set — admin panel is DISABLED until you set one in .env")
if not FIREBASE_SERVICE_ACCOUNT_JSON:
    print("⚠️  FIREBASE_SERVICE_ACCOUNT_JSON not set — Google/Phone-OTP login is DISABLED "
          "(username+password login still works)")
