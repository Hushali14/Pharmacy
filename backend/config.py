import os
from dotenv import load_dotenv
load_dotenv()

GROQ_API_KEY   = os.getenv("GROQ_API_KEY", "")
SECRET_KEY     = os.getenv("SECRET_KEY", "")
DATABASE_URL   = os.getenv("DATABASE_URL")
DB_BACKEND     = os.getenv("DB_BACKEND", "").strip().lower()
DB_NAME        = os.getenv("DB_NAME", "neurovista.db")
UPLOAD_FOLDER  = os.getenv("UPLOAD_FOLDER", "uploads")
PORT           = int(os.getenv("PORT", 8000))
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "")
PHARMACY_USERNAME = os.getenv("PHARMACY_USERNAME", "")
PHARMACY_PASSWORD = os.getenv("PHARMACY_PASSWORD", "")
OCT_AI_API_URL = os.getenv("OCT_AI_API_URL", "").strip()


def staff_env_credentials(role: str) -> tuple[str, str]:
    if role == "admin":
        return ADMIN_USERNAME, ADMIN_PASSWORD
    if role == "pharmacy":
        return PHARMACY_USERNAME, PHARMACY_PASSWORD
    raise ValueError(f"Unsupported staff role: {role}")


def has_staff_env_credentials(role: str) -> bool:
    username, password = staff_env_credentials(role)
    return bool(username and password)


GMAIL_USER          = os.getenv("GMAIL_USER", "")
GMAIL_APP_PASSWORD  = os.getenv("GMAIL_APP_PASSWORD", "")
APP_PUBLIC_URL = os.getenv("APP_PUBLIC_URL", "").rstrip("/")
ADMIN_RECOVERY_EMAIL = os.getenv("ADMIN_RECOVERY_EMAIL", "")
PHARMACY_RECOVERY_EMAIL = os.getenv("PHARMACY_RECOVERY_EMAIL", "")

# The ONLY mailbox allowed to create / unlock the doctor (admin) and pharmacy
# staff accounts. A 6-digit code is emailed here during first-time setup.
STAFF_ALLOWED_EMAIL = os.getenv("STAFF_ALLOWED_EMAIL", "betic.ghrce@raisoni.net").strip().casefold()
# Optional fixed secret for the hidden staff-portal URL (/s/<key>/admin).
# Leave empty to auto-generate one and keep it in a file next to the database.
STAFF_PORTAL_KEY = os.getenv("STAFF_PORTAL_KEY", "").strip()

# Firebase Authentication — used only to verify Google Sign-In / Phone OTP
# identity tokens issued client-side by the Firebase JS SDK. Patient data
# itself never leaves this backend/SQLite — Firebase's only job is proving
# "this really is the phone number / Google account it claims to be."
# Paste the full service-account JSON (Firebase Console → Project Settings
# → Service Accounts → Generate new private key) as a single-line string
# into this env var.
FIREBASE_SERVICE_ACCOUNT_JSON = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON", "")
FIREBASE_API_KEY = os.getenv("FIREBASE_API_KEY", "")
FIREBASE_AUTH_DOMAIN = os.getenv("FIREBASE_AUTH_DOMAIN", "")
FIREBASE_PROJECT_ID = os.getenv("FIREBASE_PROJECT_ID", "")
FIREBASE_STORAGE_BUCKET = os.getenv("FIREBASE_STORAGE_BUCKET", "")
FIREBASE_MESSAGING_SENDER_ID = os.getenv("FIREBASE_MESSAGING_SENDER_ID", "")
FIREBASE_APP_ID = os.getenv("FIREBASE_APP_ID", "")

if not GROQ_API_KEY:
    print("[WARNING] GROQ_API_KEY not set — AI will use fallback responses")
if not GMAIL_USER or not GMAIL_APP_PASSWORD:
    print("[WARNING] GMAIL_USER / GMAIL_APP_PASSWORD not set — staff verification codes will be printed in this console instead of emailed")
if not FIREBASE_SERVICE_ACCOUNT_JSON:
    print("[WARNING] FIREBASE_SERVICE_ACCOUNT_JSON not set — Firebase ID token verification is disabled")
if not all((
    FIREBASE_API_KEY, FIREBASE_AUTH_DOMAIN, FIREBASE_PROJECT_ID,
    FIREBASE_STORAGE_BUCKET, FIREBASE_MESSAGING_SENDER_ID, FIREBASE_APP_ID,
)):
    print("[WARNING] Firebase Web App settings are incomplete — Google/Phone sign-in is disabled")
# Add this at the very bottom of config.py
print(f"DEBUG CHECK: Admin Username is [{ADMIN_USERNAME}]")
print(f"DEBUG CHECK: Admin Password is [{ADMIN_PASSWORD}]")