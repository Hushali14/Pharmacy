import os
import psycopg
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

print("DATABASE_URL found:", bool(DATABASE_URL))

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL nahi mila. .env file check karo.")

try:
    conn = psycopg.connect(DATABASE_URL)

    with conn.cursor() as cur:
        cur.execute("SELECT current_database(), current_user;")
        result = cur.fetchone()

    print("================================")
    print("✅ SUPABASE CONNECTION SUCCESSFUL")
    print("Database:", result[0])
    print("User:", result[1])
    print("================================")

    conn.close()

except Exception as e:
    print("================================")
    print("❌ CONNECTION FAILED")
    print("Error:", type(e).__name__)
    print(e)
    print("================================")