from __future__ import annotations
import sqlite3, hashlib
from datetime import date, datetime, timedelta, timezone
from typing import Optional, List, Dict
from config import DB_BACKEND, DB_NAME, DATABASE_URL


class _SQLiteCursor(sqlite3.Cursor):
    def execute(self, query, parameters=()):
        return super().execute(query.replace("%s", "?"), parameters)


class _SQLiteConnection(sqlite3.Connection):
    def cursor(self, factory=None):
        return super().cursor(factory or _SQLiteCursor)


def is_postgres() -> bool:
    return DB_BACKEND != "sqlite" and bool(DATABASE_URL)

_pg_pool = None


def get_conn():
    if is_postgres():
        global _pg_pool
        import psycopg
        from psycopg.rows import dict_row
        if _pg_pool is None:
            from psycopg_pool import ConnectionPool
            _pg_pool = ConnectionPool(
                conninfo=DATABASE_URL,
                kwargs={"row_factory": dict_row,
                        "connect_timeout": 10,
                        "keepalives": 1,
                        "keepalives_idle": 30,
                        "keepalives_interval": 10,
                        "keepalives_count": 3},
                min_size=1,
                max_size=10,
                open=True,
            )
        conn = _pg_pool.getconn()
        conn.close = lambda: _pg_pool.putconn(conn)
        return conn
    conn = sqlite3.connect(DB_NAME, factory=_SQLiteConnection)
    conn.row_factory = sqlite3.Row
    return conn


def _insert_id(cursor, query, params) -> int:
    """Insert a row and return its generated ID on either supported backend."""
    if is_postgres():
        cursor.execute(f"{query} RETURNING id", params)
        row = cursor.fetchone()
        if row is None:
            raise RuntimeError("INSERT did not return an id")
        return row["id"]

    cursor.execute(query, params)
    cursor.execute("SELECT last_insert_rowid()")
    row = cursor.fetchone()
    if row is None:
        raise RuntimeError("INSERT did not return an id")
    return row[0]


def compute_age_years(dob_str: str) -> int:
    """Computes whole-years age from a 'YYYY-MM-DD' date-of-birth string.
    Registration now collects DOB via a calendar picker only — age is
    always derived from it server-side instead of being asked separately,
    so the two can never disagree with each other."""
    y, m, d = (int(p) for p in dob_str.split("-"))
    born = date(y, m, d)
    today = date.today()
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))

def init_db():
    conn = get_conn(); c = conn.cursor()

    if is_postgres():
        c.execute("""CREATE TABLE IF NOT EXISTS patients (
            id                BIGSERIAL PRIMARY KEY,
            user_id           INTEGER,
            child_name        TEXT NOT NULL,
            child_age_years   INTEGER NOT NULL CHECK(child_age_years BETWEEN 0 AND 120),
            child_age_months  INTEGER DEFAULT 0,
            child_dob         TEXT,
            child_sex         TEXT,
            aadhaar_number    TEXT,
            guardian_name     TEXT NOT NULL,
            guardian_relation TEXT DEFAULT 'Parent',
            phone             TEXT NOT NULL,
            address           TEXT,
            mr_no             TEXT,
            language          TEXT DEFAULT 'en',
            current_module    INTEGER DEFAULT 1,
            created_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS consent (
            id              BIGSERIAL PRIMARY KEY,
            patient_id      INTEGER UNIQUE NOT NULL,
            data_consent    INTEGER DEFAULT 0,
            photo_consent   INTEGER DEFAULT 0,
            research_consent INTEGER DEFAULT 0,
            signed_at       TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS clinical_history (
            id                        BIGSERIAL PRIMARY KEY,
            patient_id                INTEGER UNIQUE NOT NULL,
            chief_complaint           TEXT,
            eye_affected              TEXT,
            since_when                TEXT,
            squint_type               TEXT,
            frequency                 TEXT,
            birth_type                TEXT,
            delivery_type             TEXT,
            birth_weight              TEXT,
            birth_complications       TEXT,
            nicu_admission            TEXT,
            jaundice                  TEXT,
            neck_holding_age          TEXT,
            sitting_age               TEXT,
            walking_age               TEXT,
            talking_age               TEXT,
            milestone_delay           TEXT,
            seizures                  TEXT,
            systemic_disease          TEXT,
            systemic_surgery          TEXT,
            immunisation_status       TEXT,
            maternal_antenatal_history TEXT,
            family_history            TEXT,
            consanguinity              TEXT,
            conception_type             TEXT,
            previous_glasses          TEXT,
            previous_surgery          TEXT,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS symptoms (
            id              BIGSERIAL PRIMARY KEY,
            patient_id      INTEGER UNIQUE NOT NULL,
            eye_turn        TEXT,
            eye_rubbing     TEXT,
            headache        TEXT,
            photophobia     TEXT,
            nystagmus       TEXT,
            ptosis          TEXT,
            head_tilt       TEXT,
            double_vision   TEXT,
            symptom_score   INTEGER DEFAULT 0,
            risk_flags      TEXT,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS conversations (
            id          BIGSERIAL PRIMARY KEY,
            patient_id  INTEGER NOT NULL,
            module      INTEGER DEFAULT 1,
            role        TEXT NOT NULL,
            message     TEXT NOT NULL,
            language    TEXT DEFAULT 'en',
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS patient_files (
            id          BIGSERIAL PRIMARY KEY,
            patient_id  INTEGER NOT NULL,
            file_name   TEXT NOT NULL,
            file_path   TEXT NOT NULL,
            file_type   TEXT DEFAULT 'general',
            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS appointments (
            id                  BIGSERIAL PRIMARY KEY,
            patient_id          INTEGER UNIQUE NOT NULL,
            visit_type          TEXT,
            preferred_datetime  TEXT,
            special_needs       TEXT,
            confirmed_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS video_sessions (
            id             BIGSERIAL PRIMARY KEY,
            patient_id     INTEGER NOT NULL,
            scheduled_at   TEXT NOT NULL UNIQUE,
            duration_min   INTEGER DEFAULT 30,
            status         TEXT DEFAULT 'scheduled',
            meeting_url    TEXT NOT NULL,
            created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS module_progress (
            patient_id  INTEGER NOT NULL,
            module      INTEGER NOT NULL,
            step        INTEGER DEFAULT 0,
            PRIMARY KEY(patient_id, module),
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS users (
            id            BIGSERIAL PRIMARY KEY,
            username      TEXT UNIQUE NOT NULL,
            contact       TEXT UNIQUE NOT NULL,
            contact_type  TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            token         TEXT,
            firebase_uid  TEXT,
            auth_provider TEXT DEFAULT 'password',
            created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_firebase_uid ON users(firebase_uid)")
        c.execute("""CREATE TABLE IF NOT EXISTS staff_accounts (
            role          TEXT PRIMARY KEY,
            username      TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            recovery_email TEXT NOT NULL DEFAULT '',
            updated_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS auth_sessions (
            token_hash   TEXT PRIMARY KEY,
            account_type TEXT NOT NULL,
            account_id   TEXT NOT NULL,
            expires_at   TIMESTAMP NOT NULL,
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_auth_sessions_expiry ON auth_sessions(expires_at)")
        c.execute("""CREATE TABLE IF NOT EXISTS password_reset_tokens (
            token_hash   TEXT PRIMARY KEY,
            account_type TEXT NOT NULL,
            account_id   TEXT NOT NULL,
            request_key  TEXT NOT NULL,
            request_ip   TEXT NOT NULL,
            expires_at   TIMESTAMP NOT NULL,
            used_at      TIMESTAMP,
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")
        c.execute(
            "ALTER TABLE password_reset_tokens ADD COLUMN IF NOT EXISTS request_ip TEXT NOT NULL DEFAULT ''"
        )
        c.execute("""CREATE INDEX IF NOT EXISTS idx_password_reset_rate_limit
                     ON password_reset_tokens(request_key, created_at)""")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_password_reset_ip_rate_limit
                     ON password_reset_tokens(request_ip, created_at)""")
        c.execute("""CREATE TABLE IF NOT EXISTS exam_findings (
            id           BIGSERIAL PRIMARY KEY,
            patient_id   INTEGER NOT NULL,
            field_name   TEXT NOT NULL,
            right_value  TEXT DEFAULT '',
            left_value   TEXT DEFAULT '',
            source       TEXT DEFAULT 'voice',
            updated_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(patient_id, field_name)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS gaze_photos (
            id           BIGSERIAL PRIMARY KEY,
            patient_id   INTEGER NOT NULL,
            position     TEXT NOT NULL,
            filename     TEXT NOT NULL,
            confidence   TEXT DEFAULT 'medium',
            crop_y       REAL DEFAULT 0.3,
            uploaded_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(patient_id, position)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS reminders (
            id             BIGSERIAL PRIMARY KEY,
            patient_id     INTEGER NOT NULL,
            appointment_id INTEGER NOT NULL,
            kind           TEXT NOT NULL,
            due_at         TIMESTAMP NOT NULL,
            sent_at        TIMESTAMP,
            channel        TEXT DEFAULT 'email',
            status         TEXT DEFAULT 'pending',
            created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id),
            FOREIGN KEY(appointment_id) REFERENCES appointments(id),
            UNIQUE(appointment_id, kind)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS escalations (
            id           BIGSERIAL PRIMARY KEY,
            patient_id   INTEGER,
            tier         TEXT NOT NULL,
            source_agent TEXT NOT NULL,
            reason       TEXT NOT NULL,
            context      TEXT,
            status       TEXT DEFAULT 'open',
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            resolved_at  TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS doctor_tasks (
            id           BIGSERIAL PRIMARY KEY,
            patient_id   INTEGER,
            title        TEXT NOT NULL,
            detail       TEXT,
            due_date     TEXT,
            status       TEXT DEFAULT 'open',
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS clinical_insights_log (
            id           BIGSERIAL PRIMARY KEY,
            patient_id   INTEGER NOT NULL,
            query        TEXT NOT NULL,
            response     TEXT NOT NULL,
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS family_shares (
            id           BIGSERIAL PRIMARY KEY,
            patient_id   INTEGER NOT NULL,
            token        TEXT UNIQUE NOT NULL,
            label        TEXT,
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            revoked      INTEGER DEFAULT 0,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

        # ── Second batch of CareFlow-gap agents (orchestration + remaining gaps) ──

        # A39 — Master Orchestrator: every routing decision it makes, so any
        # handoff chain between agents is replayable/auditable.
        c.execute("""CREATE TABLE IF NOT EXISTS orchestrator_events (
            id           BIGSERIAL PRIMARY KEY,
            patient_id   INTEGER,
            event_type   TEXT NOT NULL,
            agents_run   TEXT NOT NULL,
            summary      TEXT,
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")

        # A40 — Agent Health Monitor: one row per agent invocation.
        c.execute("""CREATE TABLE IF NOT EXISTS agent_health_log (
            id           BIGSERIAL PRIMARY KEY,
            agent_id     TEXT NOT NULL,
            status       TEXT NOT NULL,
            latency_ms   INTEGER DEFAULT 0,
            detail       TEXT,
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")

        # A41 — Context Manager: audit trail of every agent reading/writing
        # the shared patient context graph (patient-accessible per DPDP/Privacy Act).
        c.execute("""CREATE TABLE IF NOT EXISTS context_audit_log (
            id           BIGSERIAL PRIMARY KEY,
            patient_id   INTEGER NOT NULL,
            agent_id     TEXT NOT NULL,
            action       TEXT NOT NULL,
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

        # A04 — Medication Reminder Agent
        c.execute("""CREATE TABLE IF NOT EXISTS medications (
            id            BIGSERIAL PRIMARY KEY,
            patient_id    INTEGER NOT NULL,
            drug_name     TEXT NOT NULL,
            dosage        TEXT,
            frequency     TEXT NOT NULL,
            times_per_day INTEGER DEFAULT 1,
            start_date    TEXT NOT NULL,
            end_date      TEXT,
            instructions  TEXT,
            active        INTEGER DEFAULT 1,
            created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS medication_reminders (
            id            BIGSERIAL PRIMARY KEY,
            medication_id INTEGER NOT NULL,
            patient_id    INTEGER NOT NULL,
            due_at        TIMESTAMP NOT NULL,
            sent_at       TIMESTAMP,
            confirmed     INTEGER DEFAULT 0,
            status        TEXT DEFAULT 'pending',
            created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(medication_id) REFERENCES medications(id),
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

        # A11 — Referral Drafting Agent
        c.execute("""CREATE TABLE IF NOT EXISTS referrals (
            id              BIGSERIAL PRIMARY KEY,
            patient_id      INTEGER NOT NULL,
            specialist_type TEXT NOT NULL,
            reason          TEXT NOT NULL,
            draft_letter    TEXT NOT NULL,
            status          TEXT DEFAULT 'draft',
            approved_at     TIMESTAMP,
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

        # A12 — Care Gap Agent
        c.execute("""CREATE TABLE IF NOT EXISTS care_gaps (
            id           BIGSERIAL PRIMARY KEY,
            patient_id   INTEGER NOT NULL,
            gap_type     TEXT NOT NULL,
            description  TEXT NOT NULL,
            severity     TEXT DEFAULT 'routine',
            status       TEXT DEFAULT 'open',
            detected_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            resolved_at  TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

        # A09 — Clinical Scribe Agent: AI-drafted SOAP notes awaiting clinician approval.
        c.execute("""CREATE TABLE IF NOT EXISTS soap_notes (
            id             BIGSERIAL PRIMARY KEY,
            patient_id     INTEGER NOT NULL,
            subjective     TEXT, objective TEXT, assessment TEXT, plan TEXT,
            ai_generated   INTEGER DEFAULT 1,
            approved       INTEGER DEFAULT 0,
            approved_at    TIMESTAMP,
            created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

        # A16 — Clinical Coding Agent
        c.execute("""CREATE TABLE IF NOT EXISTS coding_suggestions (
            id           BIGSERIAL PRIMARY KEY,
            patient_id   INTEGER NOT NULL,
            diagnosis    TEXT NOT NULL,
            icd10_code   TEXT, snomed_code TEXT,
            approved     INTEGER DEFAULT 0,
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")
    else:
        # Core patient record (Module 1 — Registration Agent)
        c.execute("""CREATE TABLE IF NOT EXISTS patients (
            id                INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id           INTEGER,
            child_name        TEXT NOT NULL,
            child_age_years   INTEGER NOT NULL CHECK(child_age_years BETWEEN 0 AND 120),
            child_age_months  INTEGER DEFAULT 0,
            child_dob         TEXT,
            child_sex         TEXT,
            aadhaar_number    TEXT,
            guardian_name     TEXT NOT NULL,
            guardian_relation TEXT DEFAULT 'Parent',
            phone             TEXT NOT NULL,
            address           TEXT,
            mr_no             TEXT,
            language          TEXT DEFAULT 'en',
            current_module    INTEGER DEFAULT 1,
            created_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")

        # Module 2 — Consent Agent
        c.execute("""CREATE TABLE IF NOT EXISTS consent (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id      INTEGER UNIQUE NOT NULL,
            data_consent    INTEGER DEFAULT 0,
            photo_consent   INTEGER DEFAULT 0,
            research_consent INTEGER DEFAULT 0,
            signed_at       TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

        # Module 3 — History Collection Agent
        c.execute("""CREATE TABLE IF NOT EXISTS clinical_history (
            id                        INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id                INTEGER UNIQUE NOT NULL,
            chief_complaint           TEXT,
            eye_affected              TEXT,
            since_when                TEXT,
            squint_type               TEXT,
            frequency                 TEXT,
            birth_type                TEXT,
            delivery_type             TEXT,
            birth_weight              TEXT,
            birth_complications       TEXT,
            nicu_admission            TEXT,
            jaundice                  TEXT,
            neck_holding_age          TEXT,
            sitting_age               TEXT,
            walking_age               TEXT,
            talking_age               TEXT,
            milestone_delay           TEXT,
            seizures                  TEXT,
            systemic_disease          TEXT,
            systemic_surgery          TEXT,
            immunisation_status       TEXT,
            maternal_antenatal_history TEXT,
            family_history            TEXT,
            consanguinity              TEXT,
            conception_type             TEXT,
            previous_glasses          TEXT,
            previous_surgery          TEXT,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

        # Migration: add any new columns to a pre-existing clinical_history table
        # (CREATE TABLE IF NOT EXISTS above is a no-op if the table already exists,
        # so older databases need these columns added explicitly).
        _new_history_columns = ["frequency", "systemic_disease", "systemic_surgery",
                                 "immunisation_status", "maternal_antenatal_history", "consanguinity",
                                 "conception_type"]
        for col in _new_history_columns:
            try:
                c.execute(f"ALTER TABLE clinical_history ADD COLUMN {col} TEXT")
            except sqlite3.OperationalError:
                pass  # column already exists

        # Module 4 — Symptom Checker Agent
        c.execute("""CREATE TABLE IF NOT EXISTS symptoms (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id      INTEGER UNIQUE NOT NULL,
            eye_turn        TEXT,
            eye_rubbing     TEXT,
            headache        TEXT,
            photophobia     TEXT,
            nystagmus       TEXT,
            ptosis          TEXT,
            head_tilt       TEXT,
            double_vision   TEXT,
            symptom_score   INTEGER DEFAULT 0,
            risk_flags      TEXT,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

        # Conversations (all modules share this)
        c.execute("""CREATE TABLE IF NOT EXISTS conversations (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id  INTEGER NOT NULL,
            module      INTEGER DEFAULT 1,
            role        TEXT NOT NULL,
            message     TEXT NOT NULL,
            language    TEXT DEFAULT 'en',
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

        # Files
        c.execute("""CREATE TABLE IF NOT EXISTS patient_files (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id  INTEGER NOT NULL,
            file_name   TEXT NOT NULL,
            file_path   TEXT NOT NULL,
            file_type   TEXT DEFAULT 'general',
            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

        # Module 5 — Appointment Agent
        c.execute("""CREATE TABLE IF NOT EXISTS appointments (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id          INTEGER UNIQUE NOT NULL,
            visit_type          TEXT,
            preferred_datetime  TEXT,
            special_needs       TEXT,
            confirmed_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

        # Telemedicine sessions use a separate slot registry so a video call can
        # never be double-booked, even when two clients request the same time.
        c.execute("""CREATE TABLE IF NOT EXISTS video_sessions (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id     INTEGER NOT NULL,
            scheduled_at   TEXT NOT NULL UNIQUE,
            duration_min   INTEGER DEFAULT 30,
            status         TEXT DEFAULT 'scheduled',
            meeting_url    TEXT NOT NULL,
            created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

        # Server-side conversation state machine — tracks exactly which question
        # (step) each patient is on, per module, so the AI can never skip,
        # repeat, or re-order questions.
        c.execute("""CREATE TABLE IF NOT EXISTS module_progress (
            patient_id  INTEGER NOT NULL,
            module      INTEGER NOT NULL,
            step        INTEGER DEFAULT 0,
            PRIMARY KEY(patient_id, module),
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

        # Basic patient accounts — username + phone-or-email + password.
        # Deliberately simple (no OAuth, no email verification): a login gate
        # so booking confirmations have somewhere to be sent, not a full
        # identity system.
        c.execute("""CREATE TABLE IF NOT EXISTS users (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            username      TEXT UNIQUE NOT NULL,
            contact       TEXT UNIQUE NOT NULL,
            contact_type  TEXT NOT NULL,          -- 'email' or 'phone'
            password_hash TEXT NOT NULL,          -- '' (empty) for Firebase-only accounts — see auth_provider
            token         TEXT,
            created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")

        # Migration: existing DBs created before Firebase login was added won't
        # have these columns yet. ALTER TABLE ADD COLUMN is a no-op-safe way to
        # backfill them without touching existing rows (SQLite has no
        # "ADD COLUMN IF NOT EXISTS", so we probe and swallow the duplicate-
        # column error instead).
        for coldef in ("firebase_uid TEXT", "auth_provider TEXT DEFAULT 'password'"):
            try:
                c.execute(f"ALTER TABLE users ADD COLUMN {coldef}")
            except sqlite3.OperationalError:
                pass  # column already exists
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_firebase_uid ON users(firebase_uid)")
        c.execute("""CREATE TABLE IF NOT EXISTS staff_accounts (
            role          TEXT PRIMARY KEY,
            username      TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            recovery_email TEXT NOT NULL DEFAULT '',
            updated_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS auth_sessions (
            token_hash   TEXT PRIMARY KEY,
            account_type TEXT NOT NULL,
            account_id   TEXT NOT NULL,
            expires_at   TIMESTAMP NOT NULL,
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_auth_sessions_expiry ON auth_sessions(expires_at)")
        c.execute("""CREATE TABLE IF NOT EXISTS password_reset_tokens (
            token_hash   TEXT PRIMARY KEY,
            account_type TEXT NOT NULL,
            account_id   TEXT NOT NULL,
            request_key  TEXT NOT NULL,
            request_ip   TEXT NOT NULL,
            expires_at   TIMESTAMP NOT NULL,
            used_at      TIMESTAMP,
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")
        try:
            c.execute(
                "ALTER TABLE password_reset_tokens ADD COLUMN request_ip TEXT NOT NULL DEFAULT ''"
            )
        except sqlite3.OperationalError as exc:
            if "duplicate column name" not in str(exc).casefold():
                raise
        c.execute("""CREATE INDEX IF NOT EXISTS idx_password_reset_rate_limit
                     ON password_reset_tokens(request_key, created_at)""")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_password_reset_ip_rate_limit
                     ON password_reset_tokens(request_ip, created_at)""")

        # Doctor's in-person exam findings (Strabismus Evaluation Sheet) — one row
        # per clinical field, per patient, with right/left eye values. Free-form
        # field names (not fixed columns) since the sheet has 40+ possible fields
        # and the doctor may dictate any subset of them in any order.
        c.execute("""CREATE TABLE IF NOT EXISTS exam_findings (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id   INTEGER NOT NULL,
            field_name   TEXT NOT NULL,
            right_value  TEXT DEFAULT '',
            left_value   TEXT DEFAULT '',
            source       TEXT DEFAULT 'voice',   -- 'voice' or 'manual'
            updated_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(patient_id, field_name)
        )""")

        # 9-Gaze photo grid — doctor uploads/captures photos in any order, each
        # is auto-classified (by AI, from iris/pupil position) into one of the
        # 9 standard gaze directions and slotted into that grid cell.
        c.execute("""CREATE TABLE IF NOT EXISTS gaze_photos (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id   INTEGER NOT NULL,
            position     TEXT NOT NULL,   -- up_left, up, up_right, left, primary, right, down_left, down, down_right
            filename     TEXT NOT NULL,
            confidence   TEXT DEFAULT 'medium',
            crop_y       REAL DEFAULT 0.3,   -- 0.0-1.0, vertical crop center — doctor-adjustable by tapping the photo
            uploaded_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(patient_id, position)
        )""")

        # ── CareFlow-mapped agents (added to close MVP agent-registry gaps) ────────

        # A08 — Appointment Reminder Agent: one row per reminder "slot" (48h/24h/2h
        # + post-visit follow-up) generated per appointment; a cron/admin action
        # marks each sent so the same reminder is never sent twice.
        c.execute("""CREATE TABLE IF NOT EXISTS reminders (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id     INTEGER NOT NULL,
            appointment_id INTEGER NOT NULL,
            kind           TEXT NOT NULL,   -- '48h','24h','2h','followup'
            due_at         TIMESTAMP NOT NULL,
            sent_at        TIMESTAMP,
            channel        TEXT DEFAULT 'email',   -- 'email' today; 'sms'/'whatsapp' once Twilio is wired in
            status         TEXT DEFAULT 'pending',  -- 'pending','sent','failed','cancelled'
            created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id),
            FOREIGN KEY(appointment_id) REFERENCES appointments(id),
            UNIQUE(appointment_id, kind)
        )""")

        # A42 — Human Handoff Coordinator: every AI-to-human escalation, three
        # tiers (soft/urgent/emergency), with full context handed to staff.
        c.execute("""CREATE TABLE IF NOT EXISTS escalations (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id   INTEGER,
            tier         TEXT NOT NULL,     -- 'soft','urgent','emergency'
            source_agent TEXT NOT NULL,     -- which agent/module raised it
            reason       TEXT NOT NULL,
            context      TEXT,              -- JSON blob: whatever the raising agent thinks staff needs
            status       TEXT DEFAULT 'open',  -- 'open','acknowledged','resolved'
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            resolved_at  TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

        # A13 — Clinical Assistant Agent: doctor-facing follow-up/task reminders
        # (e.g. "review OCT in 2 weeks") separate from patient appointments.
        c.execute("""CREATE TABLE IF NOT EXISTS doctor_tasks (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id   INTEGER,
            title        TEXT NOT NULL,
            detail       TEXT,
            due_date     TEXT,             -- 'YYYY-MM-DD'
            status       TEXT DEFAULT 'open',  -- 'open','done'
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

        # A10 — Clinical Insights Agent: log of advisory panels shown to the
        # doctor, so the "advisory only, never autonomous" clinical-governance
        # guardrail is auditable after the fact.
        c.execute("""CREATE TABLE IF NOT EXISTS clinical_insights_log (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id   INTEGER NOT NULL,
            query        TEXT NOT NULL,
            response     TEXT NOT NULL,
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

        # A41 — Context Manager Agent: family read-only share tokens (Family
        # Record Sharing module). No consent workflow for India MVP per spec —
        # a clinic admin/doctor issues the link directly; token itself is the
        # access control (revocable, no login required for the family member).
        c.execute("""CREATE TABLE IF NOT EXISTS family_shares (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id   INTEGER NOT NULL,
            token        TEXT UNIQUE NOT NULL,
            label        TEXT,             -- e.g. 'Mother', 'Grandfather' — free text, doctor's note
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            revoked      INTEGER DEFAULT 0,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

        # ── Second batch of CareFlow-gap agents (orchestration + remaining gaps) ──

        # A39 — Master Orchestrator: every routing decision it makes, so any
        # handoff chain between agents is replayable/auditable.
        c.execute("""CREATE TABLE IF NOT EXISTS orchestrator_events (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id   INTEGER,
            event_type   TEXT NOT NULL,
            agents_run   TEXT NOT NULL,   -- JSON list of agent IDs run, in order
            summary      TEXT,
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")

        # A40 — Agent Health Monitor: one row per agent invocation, used to
        # compute per-agent success rate / latency / hallucination-risk flags.
        c.execute("""CREATE TABLE IF NOT EXISTS agent_health_log (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            agent_id     TEXT NOT NULL,       -- e.g. 'A03', 'A11'
            status       TEXT NOT NULL,       -- 'ok','error','degraded'
            latency_ms   INTEGER DEFAULT 0,
            detail       TEXT,
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")

        # A41 — Context Manager: audit trail of every agent reading/writing
        # the shared patient context graph (patient-accessible per DPDP/Privacy Act).
        c.execute("""CREATE TABLE IF NOT EXISTS context_audit_log (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id   INTEGER NOT NULL,
            agent_id     TEXT NOT NULL,
            action       TEXT NOT NULL,       -- 'read' or 'write:<field>'
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

        # A04 — Medication Reminder Agent
        c.execute("""CREATE TABLE IF NOT EXISTS medications (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id    INTEGER NOT NULL,
            drug_name     TEXT NOT NULL,
            dosage        TEXT,
            frequency     TEXT NOT NULL,       -- free text, e.g. 'twice daily'
            times_per_day INTEGER DEFAULT 1,
            start_date    TEXT NOT NULL,       -- 'YYYY-MM-DD'
            end_date      TEXT,
            instructions  TEXT,
            active        INTEGER DEFAULT 1,
            created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS medication_reminders (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            medication_id INTEGER NOT NULL,
            patient_id    INTEGER NOT NULL,
            due_at        TIMESTAMP NOT NULL,
            sent_at       TIMESTAMP,
            confirmed     INTEGER DEFAULT 0,   -- did guardian mark dose taken
            status        TEXT DEFAULT 'pending',  -- pending, sent, missed, confirmed
            created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(medication_id) REFERENCES medications(id),
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

        # A11 — Referral Drafting Agent
        c.execute("""CREATE TABLE IF NOT EXISTS referrals (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id      INTEGER NOT NULL,
            specialist_type TEXT NOT NULL,
            reason          TEXT NOT NULL,
            draft_letter    TEXT NOT NULL,
            status          TEXT DEFAULT 'draft',  -- draft, approved, sent
            approved_at     TIMESTAMP,
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

        # A12 — Care Gap Agent
        c.execute("""CREATE TABLE IF NOT EXISTS care_gaps (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id   INTEGER NOT NULL,
            gap_type     TEXT NOT NULL,        -- 'overdue_followup','missing_consent','stale_intake',...
            description  TEXT NOT NULL,
            severity     TEXT DEFAULT 'routine',  -- routine, priority
            status       TEXT DEFAULT 'open',  -- open, resolved
            detected_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            resolved_at  TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

        # A09 — Clinical Scribe Agent: AI-drafted SOAP notes awaiting clinician approval.
        c.execute("""CREATE TABLE IF NOT EXISTS soap_notes (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id     INTEGER NOT NULL,
            subjective     TEXT, objective TEXT, assessment TEXT, plan TEXT,
            ai_generated   INTEGER DEFAULT 1,
            approved       INTEGER DEFAULT 0,
            approved_at    TIMESTAMP,
            created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

        # A16 — Clinical Coding Agent
        c.execute("""CREATE TABLE IF NOT EXISTS coding_suggestions (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id   INTEGER NOT NULL,
            diagnosis    TEXT NOT NULL,
            icd10_code   TEXT, snomed_code TEXT,
            approved     INTEGER DEFAULT 0,
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")

    # ── Staff (doctor / pharmacy) first-time setup ───────────────────────
    # setup_done=0 means the account has not been created by a real person yet
    # (older databases may hold env-seeded rows — those are ignored until the
    # owner completes the one-time setup).
    if is_postgres():
        c.execute("ALTER TABLE staff_accounts ADD COLUMN IF NOT EXISTS setup_done INTEGER NOT NULL DEFAULT 0")
    else:
        try:
            c.execute("ALTER TABLE staff_accounts ADD COLUMN setup_done INTEGER NOT NULL DEFAULT 0")
        except sqlite3.OperationalError:
            pass
    c.execute("""CREATE TABLE IF NOT EXISTS staff_otps (
        role          TEXT PRIMARY KEY,
        code_hash     TEXT NOT NULL,
        expires_at    TIMESTAMP NOT NULL,
        attempts      INTEGER NOT NULL DEFAULT 0,
        last_sent_at  TIMESTAMP NOT NULL,
        window_start  TIMESTAMP NOT NULL,
        sent_in_window INTEGER NOT NULL DEFAULT 1
    )""")

    conn.commit(); conn.close()
    print("DB initialized - 6 Layer-1 agents + 13 CareFlow-gap agent tables ready")

# ── CRUD helpers ──────────────────────────────────────────────────────────────

def save_patient(child_name, child_age_years, guardian_name, phone,
                 child_age_months=0, child_dob=None, child_sex=None,
                 guardian_relation="Parent", address=None, language="en",
                 user_id=None, aadhaar_number=None) -> int:
    conn = get_conn(); c = conn.cursor()
    pid = _insert_id(c, """INSERT INTO patients
        (user_id,child_name,child_age_years,child_age_months,child_dob,child_sex,
         guardian_name,guardian_relation,phone,address,language,aadhaar_number)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (user_id,child_name,child_age_years,child_age_months,child_dob,child_sex,
         guardian_name,guardian_relation,phone,address,language,aadhaar_number))
    conn.commit(); conn.close()
    return pid

def get_patients_by_user(user_id: int) -> List[Dict]:
    """All patients registered by this logged-in account, most recent first —
    used so a returning user sees 'you already registered' instead of being
    walked through registration again from scratch."""
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM patients WHERE user_id=%s ORDER BY created_at DESC", (user_id,))
    rows = c.fetchall(); conn.close()
    return [dict(r) for r in rows]

def save_message(patient_id, role, message, language="en", module=1):
    conn = get_conn(); c = conn.cursor()
    c.execute("INSERT INTO conversations(patient_id,module,role,message,language) VALUES(%s,%s,%s,%s,%s)",
              (patient_id, module, role, message, language))
    conn.commit(); conn.close()

def get_history(patient_id, module=None) -> List[Dict]:
    conn = get_conn(); c = conn.cursor()
    if module:
        c.execute("SELECT role,message FROM conversations WHERE patient_id=%s AND module=%s ORDER BY id ASC",
                  (patient_id, module))
    else:
        c.execute("SELECT role,message FROM conversations WHERE patient_id=%s ORDER BY id ASC", (patient_id,))
    rows = c.fetchall(); conn.close()
    return [{"role": r["role"], "content": r["message"]} for r in rows]

def get_patient(pid) -> Optional[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM patients WHERE id=%s", (pid,))
    row = c.fetchone(); conn.close()
    return dict(row) if row else None

def get_all_patients() -> List[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("""SELECT id,child_name,child_age_years,child_age_months,child_sex,
                 guardian_name,phone,language,current_module,created_at
                 FROM patients ORDER BY id DESC""")
    rows = c.fetchall(); conn.close()
    return [dict(r) for r in rows]

def get_consent(patient_id) -> Optional[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM consent WHERE patient_id=%s", (patient_id,))
    row = c.fetchone(); conn.close()
    return dict(row) if row else None

def get_appointment(patient_id) -> Optional[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM appointments WHERE patient_id=%s", (patient_id,))
    row = c.fetchone(); conn.close()
    return dict(row) if row else None

def get_clinical_history(patient_id) -> Optional[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM clinical_history WHERE patient_id=%s", (patient_id,))
    row = c.fetchone(); conn.close()
    return dict(row) if row else None

def get_symptoms(patient_id) -> Optional[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM symptoms WHERE patient_id=%s", (patient_id,))
    row = c.fetchone(); conn.close()
    return dict(row) if row else None

def get_patient_files(patient_id) -> List[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM patient_files WHERE patient_id=%s ORDER BY uploaded_at DESC", (patient_id,))
    rows = c.fetchall(); conn.close()
    return [dict(r) for r in rows]

def get_patient_file_by_id(file_id: int) -> Optional[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM patient_files WHERE id=%s", (file_id,))
    row = c.fetchone(); conn.close()
    return dict(row) if row else None

def get_full_record(patient_id) -> Optional[Dict]:
    """Everything about one patient in a single call — used by the admin panel."""
    patient = get_patient(patient_id)
    if not patient:
        return None
    return {
        "patient": patient,
        "consent": get_consent(patient_id),
        "clinical_history": get_clinical_history(patient_id),
        "symptoms": get_symptoms(patient_id),
        "appointment": get_appointment(patient_id),
        "files": get_patient_files(patient_id),
    }

def get_video_sessions(patient_id: Optional[int] = None) -> List[Dict]:
    conn = get_conn(); c = conn.cursor()
    if patient_id is None:
        c.execute("SELECT v.*, p.child_name FROM video_sessions v JOIN patients p ON p.id=v.patient_id ORDER BY v.scheduled_at ASC")
    else:
        c.execute("SELECT v.*, p.child_name FROM video_sessions v JOIN patients p ON p.id=v.patient_id WHERE v.patient_id=%s ORDER BY v.scheduled_at ASC", (patient_id,))
    rows = c.fetchall(); conn.close()
    return [dict(r) for r in rows]

def schedule_video_session(patient_id: int, requested_at: str) -> Dict:
    """Reserve the requested 30-minute slot or the next available slot."""
    try:
        requested = datetime.fromisoformat(requested_at.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("Use an ISO date/time for the requested slot")
    requested = requested.replace(second=0, microsecond=0)
    conn = get_conn(); c = conn.cursor()
    chosen = None
    for offset in range(0, 48):
        candidate = requested + timedelta(minutes=30 * offset)
        value = candidate.isoformat()
        c.execute("SELECT 1 FROM video_sessions WHERE scheduled_at=%s AND status='scheduled'", (value,))
        if not c.fetchone():
            chosen = value
            break
    if chosen is None:
        conn.close()
        raise ValueError("No video slots are available in the next 24 hours")
    meeting_url = f"https://meet.jit.si/NeuroVista-{patient_id}-{int(datetime.now().timestamp())}"
    integrity_errors = (sqlite3.IntegrityError,)
    if is_postgres():
        import psycopg
        integrity_errors += (psycopg.IntegrityError,)
    try:
        video_id = _insert_id(
            c,
            "INSERT INTO video_sessions(patient_id, scheduled_at, meeting_url) VALUES(%s,%s,%s)",
            (patient_id, chosen, meeting_url),
        )
        conn.commit()
    except integrity_errors:
        conn.rollback(); conn.close()
        return schedule_video_session(patient_id, (datetime.fromisoformat(chosen) + timedelta(minutes=30)).isoformat())
    c.execute("SELECT v.*, p.child_name FROM video_sessions v JOIN patients p ON p.id=v.patient_id WHERE v.id=%s", (video_id,))
    row = dict(c.fetchone()); conn.close()
    return row

def advance_module(patient_id, module):
    conn = get_conn(); c = conn.cursor()
    c.execute("UPDATE patients SET current_module=%s WHERE id=%s", (module, patient_id))
    conn.commit(); conn.close()

def update_patient_language(patient_id, language):
    """Persists a mid-session language switch (from the menu) so it survives
    page reloads and so the admin panel / PDFs reflect the current choice —
    not just the language picked once at registration time."""
    conn = get_conn(); c = conn.cursor()
    c.execute("UPDATE patients SET language=%s WHERE id=%s", (language, patient_id))
    conn.commit(); conn.close()

_ALLOWED_PATIENT_FIELDS = {
    "child_name", "child_dob", "child_sex", "aadhaar_number",
    "guardian_name", "guardian_relation", "phone", "address",
}

def update_patient(patient_id: int, fields: dict):
    """Doctor/admin correction of registration info — patients sometimes
    mistype their name, DOB, phone, etc. during the chat, so this lets the
    admin panel fix it after the fact. Only a fixed allowlist of columns
    can be touched (never id, current_module, created_at, etc.). If child_dob
    changes, age is recomputed from it so the two never disagree."""
    fields = {k: v for k, v in fields.items() if k in _ALLOWED_PATIENT_FIELDS and v is not None}
    if not fields:
        return
    if "child_dob" in fields:
        fields["child_age_years"] = compute_age_years(fields["child_dob"])
    conn = get_conn(); c = conn.cursor()
    set_clause = ", ".join(f"{k}=%s" for k in fields)
    c.execute(f"UPDATE patients SET {set_clause} WHERE id=%s", (*fields.values(), patient_id))
    conn.commit(); conn.close()

def save_file(patient_id, file_name, file_path, file_type="general"):
    conn = get_conn(); c = conn.cursor()
    file_id = _insert_id(
        c,
        "INSERT INTO patient_files(patient_id,file_name,file_path,file_type) VALUES(%s,%s,%s,%s)",
        (patient_id, file_name, file_path, file_type),
    )
    conn.commit(); conn.close()
    return file_id

# ── Module progress state machine ──────────────────────────────────────────
# Guarantees the AI can never skip, repeat, or reorder questions: the backend
# — not the LLM — always knows exactly which step a patient is on.

def get_progress(patient_id, module) -> int:
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT step FROM module_progress WHERE patient_id=%s AND module=%s", (patient_id, module))
    row = c.fetchone()
    if row is not None:
        conn.close()
        return row["step"]
    c.execute("INSERT INTO module_progress(patient_id,module,step) VALUES(%s,%s,0)", (patient_id, module))
    conn.commit(); conn.close()
    return 0

def set_progress(patient_id, module, step):
    conn = get_conn(); c = conn.cursor()
    c.execute("""INSERT INTO module_progress(patient_id,module,step) VALUES(%s,%s,%s)
                 ON CONFLICT(patient_id,module) DO UPDATE SET step=excluded.step""",
              (patient_id, module, step))
    conn.commit(); conn.close()

# ── Structured data writers ─────────────────────────────────────────────────
# `field` is always a hardcoded constant from ai_engine.FLOWS (never raw user
# input), so building the column name into SQL here is safe.

_ALLOWED_CONSENT_FIELDS = {"data_consent", "photo_consent", "research_consent"}
_ALLOWED_HISTORY_FIELDS = {
    "chief_complaint","eye_affected","since_when","squint_type","frequency","birth_type",
    "delivery_type","birth_weight","birth_complications","milestone_delay",
    "seizures","systemic_disease","systemic_surgery","immunisation_status",
    "maternal_antenatal_history","family_history","consanguinity","conception_type",
    "previous_glasses","previous_surgery"
}
_ALLOWED_SYMPTOM_FIELDS = {
    "eye_turn","eye_rubbing","headache","photophobia","nystagmus",
    "ptosis","head_tilt","double_vision"
}
_ALLOWED_APPOINTMENT_FIELDS = {"visit_type","preferred_datetime","special_needs"}

def save_consent_field(patient_id, field, value):
    if field not in _ALLOWED_CONSENT_FIELDS: raise ValueError(f"Bad consent field {field}")
    conn = get_conn(); c = conn.cursor()
    c.execute("INSERT INTO consent(patient_id) VALUES(%s) ON CONFLICT(patient_id) DO NOTHING", (patient_id,))
    c.execute(f"UPDATE consent SET {field}=%s, signed_at=CURRENT_TIMESTAMP WHERE patient_id=%s",
              (1 if value else 0, patient_id))
    conn.commit(); conn.close()

def save_history_field(patient_id, field, value):
    if field not in _ALLOWED_HISTORY_FIELDS: raise ValueError(f"Bad history field {field}")
    conn = get_conn(); c = conn.cursor()
    c.execute("INSERT INTO clinical_history(patient_id) VALUES(%s) ON CONFLICT(patient_id) DO NOTHING", (patient_id,))
    c.execute(f"UPDATE clinical_history SET {field}=%s WHERE patient_id=%s", (value, patient_id))
    conn.commit(); conn.close()

def save_symptom_field(patient_id, field, value):
    if field not in _ALLOWED_SYMPTOM_FIELDS: raise ValueError(f"Bad symptom field {field}")
    conn = get_conn(); c = conn.cursor()
    c.execute("INSERT INTO symptoms(patient_id) VALUES(%s) ON CONFLICT(patient_id) DO NOTHING", (patient_id,))
    c.execute(f"UPDATE symptoms SET {field}=%s WHERE patient_id=%s", (value, patient_id))
    conn.commit(); conn.close()

def save_appointment_field(patient_id, field, value):
    if field not in _ALLOWED_APPOINTMENT_FIELDS: raise ValueError(f"Bad appointment field {field}")
    conn = get_conn(); c = conn.cursor()
    c.execute("INSERT INTO appointments(patient_id) VALUES(%s) ON CONFLICT(patient_id) DO NOTHING", (patient_id,))
    c.execute(f"UPDATE appointments SET {field}=%s WHERE patient_id=%s", (value, patient_id))
    conn.commit(); conn.close()
# ── Basic patient auth (username + phone-or-email + password) ────────────────

def create_user(username: str, contact: str, contact_type: str, password_hash: str) -> int:
    conn = get_conn(); c = conn.cursor()
    uid = _insert_id(
        c,
        """INSERT INTO users(username, contact, contact_type, password_hash)
           VALUES(%s,%s,%s,%s)""",
        (username, contact, contact_type, password_hash),
    )
    conn.commit(); conn.close()
    return uid

def get_user_by_username_or_contact(identifier: str) -> Optional[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute(
    "SELECT * FROM users WHERE lower(username)=lower(%s) OR lower(contact)=lower(%s)",
    (identifier, identifier)
)
    row = c.fetchone(); conn.close()
    return dict(row) if row else None

def get_user_by_contact(contact: str) -> Optional[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM users WHERE lower(contact)=lower(%s)", (contact,))
    row = c.fetchone(); conn.close()
    return dict(row) if row else None

def get_user_by_id(user_id: int) -> Optional[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM users WHERE id=%s", (user_id,))
    row = c.fetchone(); conn.close()
    return dict(row) if row else None

def get_user_by_token(token: str) -> Optional[Dict]:
    if not token:
        return None
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM users WHERE token=%s", (token,))
    row = c.fetchone(); conn.close()
    return dict(row) if row else None

def set_user_token(user_id: int, token: str):
    conn = get_conn(); c = conn.cursor()
    c.execute("UPDATE users SET token=%s WHERE id=%s", (token, user_id))
    conn.commit(); conn.close()

def update_user_password_hash(user_id: int, password_hash: str):
    conn = get_conn(); c = conn.cursor()
    c.execute("UPDATE users SET password_hash=%s WHERE id=%s", (password_hash, user_id))
    conn.commit(); conn.close()

def get_staff_account(role: str) -> Optional[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM staff_accounts WHERE role=%s", (role,))
    row = c.fetchone(); conn.close()
    return dict(row) if row else None

def get_staff_account_by_recovery_email(role: str, email: str) -> Optional[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute(
        "SELECT * FROM staff_accounts WHERE role=%s AND lower(recovery_email)=lower(%s)",
        (role, email.strip()),
    )
    row = c.fetchone(); conn.close()
    return dict(row) if row else None

def create_auth_session(
    token_hash: str, account_type: str, account_id: str, expires_at: datetime,
):
    conn = get_conn(); c = conn.cursor()
    c.execute("DELETE FROM auth_sessions WHERE expires_at <= %s", (datetime.now(timezone.utc).replace(tzinfo=None),))
    c.execute(
        """INSERT INTO auth_sessions(token_hash, account_type, account_id, expires_at)
           VALUES(%s,%s,%s,%s)""",
        (token_hash, account_type, account_id, expires_at),
    )
    conn.commit(); conn.close()

def get_auth_session(token_hash: str, account_type: Optional[str] = None) -> Optional[Dict]:
    conn = get_conn(); c = conn.cursor()
    if account_type:
        c.execute(
            """SELECT * FROM auth_sessions
               WHERE token_hash=%s AND account_type=%s AND expires_at > %s""",
            (token_hash, account_type, datetime.now(timezone.utc).replace(tzinfo=None)),
        )
    else:
        c.execute(
            "SELECT * FROM auth_sessions WHERE token_hash=%s AND expires_at > %s",
            (token_hash, datetime.now(timezone.utc).replace(tzinfo=None)),
        )
    row = c.fetchone(); conn.close()
    return dict(row) if row else None

def revoke_auth_session(token_hash: str):
    conn = get_conn(); c = conn.cursor()
    c.execute("DELETE FROM auth_sessions WHERE token_hash=%s", (token_hash,))
    conn.commit(); conn.close()

def revoke_account_sessions(account_type: str, account_id: str):
    conn = get_conn(); c = conn.cursor()
    c.execute(
        "DELETE FROM auth_sessions WHERE account_type=%s AND account_id=%s",
        (account_type, account_id),
    )
    conn.commit(); conn.close()

def seed_staff_account(role: str, username: str, password_hash: str, recovery_email: str):
    if role not in {"admin", "pharmacy"}:
        raise ValueError("Unsupported staff role.")
    conn = get_conn(); c = conn.cursor()
    c.execute(
        """INSERT INTO staff_accounts(role, username, password_hash, recovery_email)
           VALUES(%s,%s,%s,%s)
           ON CONFLICT(role) DO UPDATE SET
             username=excluded.username,
             recovery_email=CASE WHEN excluded.recovery_email <> ''
                                 THEN excluded.recovery_email
                                 ELSE staff_accounts.recovery_email END""",
        (role, username, password_hash, recovery_email.strip()),
    )
    conn.commit(); conn.close()

def count_recent_password_resets(request_key: str, request_ip: str, since: datetime) -> Dict:
    conn = get_conn(); c = conn.cursor()
    c.execute(
        """SELECT COUNT(*) AS total FROM password_reset_tokens
           WHERE request_key=%s AND created_at >= %s""",
        (request_key, since),
    )
    account_total = c.fetchone()["total"]
    c.execute(
        """SELECT COUNT(*) AS total FROM password_reset_tokens
           WHERE request_ip=%s AND created_at >= %s""",
        (request_ip, since),
    )
    ip_total = c.fetchone()["total"]
    conn.close()
    return {"account": int(account_total), "ip": int(ip_total)}

def create_password_reset_token(
    token_hash: str, account_type: str, account_id: str, request_key: str,
    request_ip: str, expires_at: datetime,
):
    conn = get_conn(); c = conn.cursor()
    c.execute("DELETE FROM password_reset_tokens WHERE expires_at < %s OR used_at IS NOT NULL",
              (datetime.now(timezone.utc).replace(tzinfo=None),))
    c.execute(
        """DELETE FROM password_reset_tokens
           WHERE account_type=%s AND account_id=%s AND used_at IS NULL""",
        (account_type, account_id),
    )
    c.execute(
        """INSERT INTO password_reset_tokens
           (token_hash, account_type, account_id, request_key, request_ip, expires_at)
           VALUES(%s,%s,%s,%s,%s,%s)""",
        (token_hash, account_type, account_id, request_key, request_ip, expires_at),
    )
    conn.commit(); conn.close()

def discard_password_reset_token(token_hash: str):
    conn = get_conn(); c = conn.cursor()
    c.execute("DELETE FROM password_reset_tokens WHERE token_hash=%s", (token_hash,))
    conn.commit(); conn.close()

def consume_password_reset_token(
    token_hash: str, password_hash: str, now: datetime,
) -> Optional[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute(
        """SELECT account_type, account_id FROM password_reset_tokens
           WHERE token_hash=%s AND used_at IS NULL AND expires_at > %s""",
        (token_hash, now),
    )
    row = c.fetchone()
    if not row:
        conn.close()
        return None
    account_type = row["account_type"]
    account_id = row["account_id"]
    c.execute(
        """UPDATE password_reset_tokens SET used_at=CURRENT_TIMESTAMP
           WHERE token_hash=%s AND used_at IS NULL AND expires_at > %s""",
        (token_hash, now),
    )
    if c.rowcount != 1:
        conn.rollback(); conn.close()
        return None
    if account_type == "patient":
        c.execute(
            "DELETE FROM auth_sessions WHERE account_type='patient' AND account_id=%s",
            (account_id,),
        )
        c.execute("UPDATE users SET password_hash=%s, token=NULL WHERE id=%s",
                  (password_hash, int(account_id)))
    elif account_type in {"admin", "pharmacy"}:
        c.execute(
            "DELETE FROM auth_sessions WHERE account_type=%s AND account_id=%s",
            (account_type, account_id),
        )
        c.execute(
            """UPDATE staff_accounts SET password_hash=%s, updated_at=CURRENT_TIMESTAMP
               WHERE role=%s""",
            (password_hash, account_id),
        )
    else:
        conn.rollback(); conn.close()
        return None
    if c.rowcount != 1:
        conn.rollback(); conn.close()
        return None
    conn.commit(); conn.close()
    return {"account_type": account_type, "account_id": account_id}

# ── Firebase-backed auth (Google Sign-In / Phone OTP) ─────────────────────────
# Firebase only ever proves identity (a verified phone number or Google
# account) — these accounts have no usable password_hash ('' placeholder,
# only satisfies the NOT NULL constraint) and can never log in via the
# password endpoint.

def get_user_by_firebase_uid(firebase_uid: str) -> Optional[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM users WHERE firebase_uid=%s", (firebase_uid,))
    row = c.fetchone(); conn.close()
    return dict(row) if row else None

def set_user_firebase_uid(user_id: int, firebase_uid: str) -> bool:
    conn = get_conn(); c = conn.cursor()
    c.execute(
        """UPDATE users SET firebase_uid=%s
           WHERE id=%s AND (firebase_uid IS NULL OR firebase_uid=%s)""",
        (firebase_uid, user_id, firebase_uid),
    )
    updated = c.rowcount == 1
    conn.commit(); conn.close()
    return updated

def create_firebase_user(firebase_uid: str, contact: str, contact_type: str,
                         username: Optional[str] = None) -> int:
    """contact_type is 'phone' or 'email' depending on which Firebase
    provider signed the token (Phone OTP vs Google Sign-In). username
    defaults to the contact itself if not given — patients rarely pick
    a username when signing in this way."""
    username = (username or contact).strip()
    conn = get_conn(); c = conn.cursor()
    # Username collisions are realistic here (two people signing in by
    # phone number alone have no chosen username) — disambiguate instead
    # of failing the login.
    base_username = username
    n = 1
    while True:
        c.execute("SELECT 1 FROM users WHERE username=%s", (username,))
        if not c.fetchone():
            break
        n += 1
        username = f"{base_username}{n}"
    uid = _insert_id(
        c,
        """INSERT INTO users(username, contact, contact_type, password_hash,
                             firebase_uid, auth_provider)
           VALUES(%s,%s,%s,%s,%s,%s)""",
        (username, contact, contact_type, "", firebase_uid, contact_type),
    )
    conn.commit(); conn.close()
    return uid

# ── Doctor exam findings (Strabismus Evaluation Sheet) ────────────────────────

def save_exam_finding(patient_id: int, field_name: str, right_value: str = "",
                       left_value: str = "", source: str = "voice"):
    """Upserts a single finding — if the doctor mentions the same field again
    (correcting themselves), it overwrites rather than duplicating. Blank
    values from a new mention don't erase a previously captured value for
    the other eye."""
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT right_value, left_value FROM exam_findings WHERE patient_id=%s AND field_name=%s",
              (patient_id, field_name))
    existing = c.fetchone()
    if existing:
        right_value = right_value or existing["right_value"]
        left_value = left_value or existing["left_value"]
    c.execute("""INSERT INTO exam_findings(patient_id, field_name, right_value, left_value, source, updated_at)
                 VALUES(%s,%s,%s,%s,%s,CURRENT_TIMESTAMP)
                 ON CONFLICT(patient_id, field_name)
                 DO UPDATE SET right_value=excluded.right_value,
                               left_value=excluded.left_value,
                               source=excluded.source,
                               updated_at=CURRENT_TIMESTAMP""",
              (patient_id, field_name, right_value, left_value, source))
    conn.commit(); conn.close()

def get_exam_findings(patient_id: int) -> List[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM exam_findings WHERE patient_id=%s ORDER BY updated_at DESC", (patient_id,))
    rows = c.fetchall(); conn.close()
    return [dict(r) for r in rows]

# ── 9-Gaze photo grid ──────────────────────────────────────────────────────

def save_gaze_photo(patient_id: int, position: str, filename: str, confidence: str = "medium", crop_y: float = 0.3):
    """Upserts by (patient_id, position) — re-uploading/re-classifying the
    same slot replaces the previous photo for it rather than duplicating.
    crop_y resets to the default bias on every new upload; use
    set_gaze_photo_crop() to adjust an existing photo's crop without
    re-uploading."""
    conn = get_conn(); c = conn.cursor()
    c.execute("""INSERT INTO gaze_photos(patient_id, position, filename, confidence, crop_y, uploaded_at)
                 VALUES(%s,%s,%s,%s,%s,CURRENT_TIMESTAMP)
                 ON CONFLICT(patient_id, position)
                 DO UPDATE SET filename=excluded.filename,
                               confidence=excluded.confidence,
                               crop_y=excluded.crop_y,
                               uploaded_at=CURRENT_TIMESTAMP""",
              (patient_id, position, filename, confidence, crop_y))
    conn.commit(); conn.close()

def set_gaze_photo_crop(patient_id: int, position: str, crop_y: float):
    conn = get_conn(); c = conn.cursor()
    c.execute("UPDATE gaze_photos SET crop_y=%s WHERE patient_id=%s AND position=%s",
              (crop_y, patient_id, position))
    conn.commit(); conn.close()

def get_gaze_photos(patient_id: int) -> List[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM gaze_photos WHERE patient_id=%s", (patient_id,))
    rows = c.fetchall(); conn.close()
    return [dict(r) for r in rows]

def delete_gaze_photo(patient_id: int, position: str):
    conn = get_conn(); c = conn.cursor()
    c.execute("DELETE FROM gaze_photos WHERE patient_id=%s AND position=%s", (patient_id, position))
    conn.commit(); conn.close()

# ── A08: Reminders ──────────────────────────────────────────────────────────

def create_reminders_for_appointment(patient_id: int, appointment_id: int, appointment_dt) -> None:
    """Creates the 48h/24h/2h pre-visit slots + 1 post-visit follow-up slot
    for a freshly booked/confirmed appointment. appointment_dt is a
    datetime. Safe to call again (ON CONFLICT DO NOTHING) if booking is edited."""
    from datetime import timedelta
    conn = get_conn(); c = conn.cursor()
    slots = [
        ("48h", appointment_dt - timedelta(hours=48)),
        ("24h", appointment_dt - timedelta(hours=24)),
        ("2h",  appointment_dt - timedelta(hours=2)),
        ("followup", appointment_dt + timedelta(hours=3)),
    ]
    for kind, due_at in slots:
        due_at_expr = "CAST(%s AS TIMESTAMP)" if is_postgres() else "%s"
        c.execute(f"""INSERT INTO reminders(patient_id, appointment_id, kind, due_at)
                      VALUES(%s,%s,%s,{due_at_expr})
                      ON CONFLICT(appointment_id, kind) DO NOTHING""",
                  (patient_id, appointment_id, kind, due_at.isoformat()))
    conn.commit(); conn.close()

def get_patient_contact(patient_id: int) -> Optional[Dict]:
    """Resolves a patient's linked-account contact (email or phone) via the
    users table, e.g. for reminder delivery. Returns None if the patient
    has no linked account (registered without logging in)."""
    conn = get_conn(); c = conn.cursor()
    c.execute("""SELECT u.contact, u.contact_type FROM users u
                 JOIN patients p ON p.user_id = u.id
                 WHERE p.id=%s""", (patient_id,))
    row = c.fetchone(); conn.close()
    return dict(row) if row else None

def get_due_reminders(now_iso: str) -> List[Dict]:
    """All pending reminders whose due_at has passed — call this from a
    scheduled job (cron / Render cron job / GitHub Action) hitting
    POST /api/reminders/run, or trigger manually from the admin panel."""
    conn = get_conn(); c = conn.cursor()
    now_expr = "CAST(%s AS TIMESTAMP)" if is_postgres() else "%s"
    c.execute(f"""SELECT r.*, p.child_name, p.phone, p.language, a.preferred_datetime, a.visit_type
                  FROM reminders r
                  JOIN patients p ON p.id = r.patient_id
                  JOIN appointments a ON a.id = r.appointment_id
                  WHERE r.status='pending' AND r.due_at <= {now_expr}
                  ORDER BY r.due_at ASC""", (now_iso,))
    rows = c.fetchall(); conn.close()
    return [dict(r) for r in rows]

def mark_reminder_sent(reminder_id: int, status: str = "sent") -> None:
    conn = get_conn(); c = conn.cursor()
    c.execute("UPDATE reminders SET status=%s, sent_at=CURRENT_TIMESTAMP WHERE id=%s", (status, reminder_id))
    conn.commit(); conn.close()

def cancel_reminders_for_appointment(appointment_id: int) -> None:
    """Called when a patient reschedules/cancels — stops stale reminders
    from firing for the old time slot."""
    conn = get_conn(); c = conn.cursor()
    c.execute("UPDATE reminders SET status='cancelled' WHERE appointment_id=%s AND status='pending'",
              (appointment_id,))
    conn.commit(); conn.close()

def list_reminders_for_patient(patient_id: int) -> List[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM reminders WHERE patient_id=%s ORDER BY due_at ASC", (patient_id,))
    rows = c.fetchall(); conn.close()
    return [dict(r) for r in rows]

# ── A42: Human Handoff Coordinator ──────────────────────────────────────────

def create_escalation(tier: str, source_agent: str, reason: str, patient_id: Optional[int] = None,
                      context: Optional[str] = None) -> int:
    conn = get_conn(); c = conn.cursor()
    eid = _insert_id(
        c,
        """INSERT INTO escalations(patient_id, tier, source_agent, reason, context)
           VALUES(%s,%s,%s,%s,%s)""",
        (patient_id, tier, source_agent, reason, context),
    )
    conn.commit(); conn.close()
    return eid

def list_escalations(status: Optional[str] = None) -> List[Dict]:
    conn = get_conn(); c = conn.cursor()
    if status:
        c.execute("SELECT * FROM escalations WHERE status=%s ORDER BY created_at DESC", (status,))
    else:
        c.execute("SELECT * FROM escalations ORDER BY created_at DESC")
    rows = c.fetchall(); conn.close()
    return [dict(r) for r in rows]

def update_escalation_status(escalation_id: int, status: str) -> None:
    conn = get_conn(); c = conn.cursor()
    if status == "resolved":
        c.execute("UPDATE escalations SET status=%s, resolved_at=CURRENT_TIMESTAMP WHERE id=%s", (status, escalation_id))
    else:
        c.execute("UPDATE escalations SET status=%s WHERE id=%s", (status, escalation_id))
    conn.commit(); conn.close()

# ── A13: Clinical Assistant Agent — doctor tasks ────────────────────────────

def create_doctor_task(title: str, patient_id: Optional[int] = None, detail: str = "",
                       due_date: Optional[str] = None) -> int:
    conn = get_conn(); c = conn.cursor()
    tid = _insert_id(
        c,
        """INSERT INTO doctor_tasks(patient_id, title, detail, due_date)
           VALUES(%s,%s,%s,%s)""",
        (patient_id, title, detail, due_date),
    )
    conn.commit(); conn.close()
    return tid

def list_doctor_tasks(status: str = "open") -> List[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("""SELECT t.*, p.child_name FROM doctor_tasks t
                 LEFT JOIN patients p ON p.id = t.patient_id
                 WHERE t.status=%s ORDER BY COALESCE(t.due_date,'9999-99-99') ASC""", (status,))
    rows = c.fetchall(); conn.close()
    return [dict(r) for r in rows]

def complete_doctor_task(task_id: int) -> None:
    conn = get_conn(); c = conn.cursor()
    c.execute("UPDATE doctor_tasks SET status='done' WHERE id=%s", (task_id,))
    conn.commit(); conn.close()

# ── A10: Clinical Insights Agent — audit log ────────────────────────────────

def log_clinical_insight(patient_id: int, query: str, response: str) -> None:
    conn = get_conn(); c = conn.cursor()
    c.execute("""INSERT INTO clinical_insights_log(patient_id, query, response)
                 VALUES(%s,%s,%s)""", (patient_id, query, response))
    conn.commit(); conn.close()

def get_clinical_insights_log(patient_id: int) -> List[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM clinical_insights_log WHERE patient_id=%s ORDER BY created_at DESC", (patient_id,))
    rows = c.fetchall(); conn.close()
    return [dict(r) for r in rows]

# -- A41: Context Manager Agent / Family Record Sharing --------------------

def create_family_share(patient_id: int, label: str = "") -> str:
    import secrets
    token = secrets.token_urlsafe(16)
    conn = get_conn(); c = conn.cursor()
    c.execute("INSERT INTO family_shares(patient_id, token, label) VALUES(%s,%s,%s)",
              (patient_id, token, label))
    conn.commit(); conn.close()
    return token

def get_family_share(token: str) -> Optional[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM family_shares WHERE token=%s AND revoked=0", (token,))
    row = c.fetchone(); conn.close()
    return dict(row) if row else None

def revoke_family_share(token: str) -> None:
    conn = get_conn(); c = conn.cursor()
    c.execute("UPDATE family_shares SET revoked=1 WHERE token=%s", (token,))
    conn.commit(); conn.close()

def list_family_shares(patient_id: int) -> List[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM family_shares WHERE patient_id=%s ORDER BY created_at DESC", (patient_id,))
    rows = c.fetchall(); conn.close()
    return [dict(r) for r in rows]

def get_unified_patient_context(patient_id: int, requesting_agent: str = "unknown") -> Optional[Dict]:
    """A41 Context Manager Agent's core function -- the single "shared brain"
    every other agent reads before acting, and writes back to, so no two
    agents ever act on stale or contradictory information. Every call is
    logged to context_audit_log (patient/DPDP/Privacy-Act accessible),
    which is what makes this the *full* Context Manager rather than just a
    read helper -- callers should always pass their own agent ID."""
    patient = get_patient(patient_id)
    if not patient:
        return None
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM clinical_history WHERE patient_id=%s", (patient_id,))
    history = c.fetchone()
    c.execute("SELECT * FROM symptoms WHERE patient_id=%s", (patient_id,))
    symptoms = c.fetchone()
    c.execute("SELECT * FROM appointments WHERE patient_id=%s", (patient_id,))
    appointment = c.fetchone()
    c.execute("SELECT * FROM consent WHERE patient_id=%s", (patient_id,))
    consent = c.fetchone()
    c.execute("SELECT * FROM escalations WHERE patient_id=%s ORDER BY created_at DESC LIMIT 10", (patient_id,))
    escalations = [dict(r) for r in c.fetchall()]
    c.execute("SELECT * FROM medications WHERE patient_id=%s AND active=1", (patient_id,))
    medications = [dict(r) for r in c.fetchall()]
    c.execute("SELECT * FROM referrals WHERE patient_id=%s ORDER BY created_at DESC", (patient_id,))
    referrals = [dict(r) for r in c.fetchall()]
    c.execute("SELECT * FROM care_gaps WHERE patient_id=%s AND status='open'", (patient_id,))
    care_gaps = [dict(r) for r in c.fetchall()]
    c.execute("SELECT * FROM clinical_insights_log WHERE patient_id=%s ORDER BY created_at DESC LIMIT 5", (patient_id,))
    recent_insights = [dict(r) for r in c.fetchall()]
    conn.commit(); conn.close()
    log_context_access(patient_id, requesting_agent, "read")
    return {
        "patient": patient,
        "consent": dict(consent) if consent else None,
        "history": dict(history) if history else None,
        "symptoms": dict(symptoms) if symptoms else None,
        "appointment": dict(appointment) if appointment else None,
        "exam_findings": get_exam_findings(patient_id),
        "escalations": escalations,
        "medications": medications,
        "referrals": referrals,
        "care_gaps": care_gaps,
        "recent_insights": recent_insights,
    }

def log_context_access(patient_id: int, agent_id: str, action: str) -> None:
    """A41 audit trail -- every agent that reads or writes shared patient
    context gets one row here. Patients/guardians can request this log
    under DPDP Act / Privacy Act right-of-access."""
    conn = get_conn(); c = conn.cursor()
    c.execute("INSERT INTO context_audit_log(patient_id, agent_id, action) VALUES(%s,%s,%s)",
              (patient_id, agent_id, action))
    conn.commit(); conn.close()

def get_context_audit_log(patient_id: int) -> List[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM context_audit_log WHERE patient_id=%s ORDER BY created_at DESC", (patient_id,))
    rows = c.fetchall(); conn.close()
    return [dict(r) for r in rows]

# -- A39/A40: Orchestrator + Agent Health Monitor ---------------------------

def log_orchestrator_event(event_type: str, agents_run: List[str], summary: str = "",
                            patient_id: Optional[int] = None) -> int:
    import json as _json
    conn = get_conn(); c = conn.cursor()
    eid = _insert_id(
        c,
        "INSERT INTO orchestrator_events(patient_id, event_type, agents_run, summary) VALUES(%s,%s,%s,%s)",
        (patient_id, event_type, _json.dumps(agents_run), summary),
    )
    conn.commit(); conn.close()
    return eid

def get_orchestrator_events(patient_id: Optional[int] = None, limit: int = 50) -> List[Dict]:
    conn = get_conn(); c = conn.cursor()
    if patient_id:
        c.execute("SELECT * FROM orchestrator_events WHERE patient_id=%s ORDER BY created_at DESC LIMIT %s",
                  (patient_id, limit))
    else:
        c.execute("SELECT * FROM orchestrator_events ORDER BY created_at DESC LIMIT %s", (limit,))
    rows = c.fetchall(); conn.close()
    return [dict(r) for r in rows]

def log_agent_health(agent_id: str, status: str, latency_ms: int = 0, detail: str = "") -> None:
    conn = get_conn(); c = conn.cursor()
    c.execute("INSERT INTO agent_health_log(agent_id, status, latency_ms, detail) VALUES(%s,%s,%s,%s)",
              (agent_id, status, latency_ms, detail))
    conn.commit(); conn.close()

def get_agent_health_summary() -> List[Dict]:
    """One row per agent: call count, error count, average latency, last-seen
    status -- what A40's health dashboard reads."""
    conn = get_conn(); c = conn.cursor()
    c.execute("""SELECT agent_id,
                        COUNT(*) as total_calls,
                        SUM(CASE WHEN status='error' THEN 1 ELSE 0 END) as error_count,
                        AVG(latency_ms) as avg_latency_ms,
                        MAX(created_at) as last_call_at
                 FROM agent_health_log GROUP BY agent_id ORDER BY agent_id""")
    rows = c.fetchall(); conn.close()
    return [dict(r) for r in rows]

# -- A04: Medication Reminder Agent ------------------------------------------

def add_medication(patient_id: int, drug_name: str, dosage: str, frequency: str,
                    times_per_day: int, start_date: str, end_date: Optional[str] = None,
                    instructions: str = "") -> int:
    conn = get_conn(); c = conn.cursor()
    mid = _insert_id(
        c,
        """INSERT INTO medications(patient_id, drug_name, dosage, frequency,
                                   times_per_day, start_date, end_date, instructions)
           VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""",
        (patient_id, drug_name, dosage, frequency, times_per_day, start_date, end_date, instructions),
    )
    conn.commit(); conn.close()
    return mid

def get_medications(patient_id: int, active_only: bool = True) -> List[Dict]:
    conn = get_conn(); c = conn.cursor()
    if active_only:
        c.execute("SELECT * FROM medications WHERE patient_id=%s AND active=1 ORDER BY created_at DESC", (patient_id,))
    else:
        c.execute("SELECT * FROM medications WHERE patient_id=%s ORDER BY created_at DESC", (patient_id,))
    rows = c.fetchall(); conn.close()
    return [dict(r) for r in rows]

def deactivate_medication(medication_id: int) -> None:
    conn = get_conn(); c = conn.cursor()
    c.execute("UPDATE medications SET active=0 WHERE id=%s", (medication_id,))
    conn.commit(); conn.close()

def queue_medication_reminder(medication_id: int, patient_id: int, due_at: str) -> int:
    conn = get_conn(); c = conn.cursor()
    due_at_expr = "CAST(%s AS TIMESTAMP)" if is_postgres() else "%s"
    rid = _insert_id(
        c,
        f"INSERT INTO medication_reminders(medication_id, patient_id, due_at) VALUES(%s,%s,{due_at_expr})",
        (medication_id, patient_id, due_at),
    )
    conn.commit(); conn.close()
    return rid

def get_due_medication_reminders(now_iso: str) -> List[Dict]:
    conn = get_conn(); c = conn.cursor()
    now_expr = "CAST(%s AS TIMESTAMP)" if is_postgres() else "%s"
    c.execute(f"""SELECT * FROM medication_reminders
                  WHERE status='pending' AND due_at<={now_expr} ORDER BY due_at ASC""", (now_iso,))
    rows = c.fetchall(); conn.close()
    return [dict(r) for r in rows]

def mark_medication_reminder_sent(reminder_id: int) -> None:
    conn = get_conn(); c = conn.cursor()
    c.execute("UPDATE medication_reminders SET status='sent', sent_at=CURRENT_TIMESTAMP WHERE id=%s", (reminder_id,))
    conn.commit(); conn.close()

def confirm_medication_dose(reminder_id: int) -> None:
    conn = get_conn(); c = conn.cursor()
    c.execute("UPDATE medication_reminders SET status='confirmed', confirmed=1 WHERE id=%s", (reminder_id,))
    conn.commit(); conn.close()

def get_missed_medication_reminders(patient_id: int) -> List[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("""SELECT * FROM medication_reminders
                 WHERE patient_id=%s AND status='sent' AND confirmed=0
                 ORDER BY due_at DESC""", (patient_id,))
    rows = c.fetchall(); conn.close()
    return [dict(r) for r in rows]

# -- A11: Referral Drafting Agent --------------------------------------------

def create_referral(patient_id: int, specialist_type: str, reason: str, draft_letter: str) -> int:
    conn = get_conn(); c = conn.cursor()
    rid = _insert_id(
        c,
        """INSERT INTO referrals(patient_id, specialist_type, reason, draft_letter)
           VALUES(%s,%s,%s,%s)""",
        (patient_id, specialist_type, reason, draft_letter),
    )
    conn.commit(); conn.close()
    return rid

def get_referrals(patient_id: Optional[int] = None) -> List[Dict]:
    conn = get_conn(); c = conn.cursor()
    if patient_id:
        c.execute("SELECT * FROM referrals WHERE patient_id=%s ORDER BY created_at DESC", (patient_id,))
    else:
        c.execute("SELECT * FROM referrals ORDER BY created_at DESC")
    rows = c.fetchall(); conn.close()
    return [dict(r) for r in rows]

def update_referral(referral_id: int, draft_letter: Optional[str] = None, status: Optional[str] = None) -> None:
    conn = get_conn(); c = conn.cursor()
    if draft_letter is not None:
        c.execute("UPDATE referrals SET draft_letter=%s WHERE id=%s", (draft_letter, referral_id))
    if status is not None:
        approved_at = "CURRENT_TIMESTAMP" if status == "approved" else None
        if status == "approved":
            c.execute("UPDATE referrals SET status=%s, approved_at=CURRENT_TIMESTAMP WHERE id=%s", (status, referral_id))
        else:
            c.execute("UPDATE referrals SET status=%s WHERE id=%s", (status, referral_id))
    conn.commit(); conn.close()

# -- A12: Care Gap Agent ------------------------------------------------------

def create_care_gap(patient_id: int, gap_type: str, description: str, severity: str = "routine") -> int:
    conn = get_conn(); c = conn.cursor()
    # avoid duplicate open gaps of the same type for the same patient
    c.execute("SELECT id FROM care_gaps WHERE patient_id=%s AND gap_type=%s AND status='open'", (patient_id, gap_type))
    existing = c.fetchone()
    if existing:
        conn.close()
        return dict(existing)["id"]
    gid = _insert_id(
        c,
        """INSERT INTO care_gaps(patient_id, gap_type, description, severity)
           VALUES(%s,%s,%s,%s)""",
        (patient_id, gap_type, description, severity),
    )
    conn.commit(); conn.close()
    return gid

def get_open_care_gaps(patient_id: Optional[int] = None) -> List[Dict]:
    conn = get_conn(); c = conn.cursor()
    if patient_id:
        c.execute("SELECT * FROM care_gaps WHERE patient_id=%s AND status='open' ORDER BY detected_at DESC", (patient_id,))
    else:
        c.execute("SELECT * FROM care_gaps WHERE status='open' ORDER BY severity DESC, detected_at DESC")
    rows = c.fetchall(); conn.close()
    return [dict(r) for r in rows]

def resolve_care_gap(gap_id: int) -> None:
    conn = get_conn(); c = conn.cursor()
    c.execute("UPDATE care_gaps SET status='resolved', resolved_at=CURRENT_TIMESTAMP WHERE id=%s", (gap_id,))
    conn.commit(); conn.close()

# -- A09: Clinical Scribe Agent (SOAP notes) ---------------------------------

def save_soap_note(patient_id: int, subjective: str, objective: str, assessment: str, plan: str) -> int:
    conn = get_conn(); c = conn.cursor()
    nid = _insert_id(
        c,
        """INSERT INTO soap_notes(patient_id, subjective, objective, assessment, plan)
           VALUES(%s,%s,%s,%s,%s)""",
        (patient_id, subjective, objective, assessment, plan),
    )
    conn.commit(); conn.close()
    return nid

def get_soap_notes(patient_id: int) -> List[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM soap_notes WHERE patient_id=%s ORDER BY created_at DESC", (patient_id,))
    rows = c.fetchall(); conn.close()
    return [dict(r) for r in rows]

def approve_soap_note(note_id: int) -> None:
    conn = get_conn(); c = conn.cursor()
    c.execute("UPDATE soap_notes SET approved=1, approved_at=CURRENT_TIMESTAMP WHERE id=%s", (note_id,))
    conn.commit(); conn.close()

# -- A16: Clinical Coding Agent -----------------------------------------------

def save_coding_suggestion(patient_id: int, diagnosis: str, icd10_code: str, snomed_code: str) -> int:
    conn = get_conn(); c = conn.cursor()
    cid = _insert_id(
        c,
        """INSERT INTO coding_suggestions(patient_id, diagnosis, icd10_code, snomed_code)
           VALUES(%s,%s,%s,%s)""",
        (patient_id, diagnosis, icd10_code, snomed_code),
    )
    conn.commit(); conn.close()
    return cid

def get_coding_suggestions(patient_id: int) -> List[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM coding_suggestions WHERE patient_id=%s ORDER BY created_at DESC", (patient_id,))
    rows = c.fetchall(); conn.close()
    return [dict(r) for r in rows]

def approve_coding_suggestion(suggestion_id: int) -> None:
    conn = get_conn(); c = conn.cursor()
    c.execute("UPDATE coding_suggestions SET approved=1 WHERE id=%s", (suggestion_id,))
    conn.commit(); conn.close()

def get_family_view(patient_id: int) -> Dict:
    """Restricted view for the Family Record Sharing module -- upcoming
    appointment + diagnosis/follow-up only. Deliberately excludes
    consultation notes, full exam findings, and history, per CareFlow spec
    ('family members cannot view clinical consultation notes')."""
    patient = get_patient(patient_id) or {}
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM appointments WHERE patient_id=%s", (patient_id,))
    appt = c.fetchone()
    c.execute("SELECT right_value, left_value FROM exam_findings WHERE patient_id=%s AND field_name='Diagnosis'",
              (patient_id,))
    diag = c.fetchone()
    conn.close()
    return {
        "patient_name": patient.get("child_name"),
        "appointment": dict(appt) if appt else None,
        "diagnosis_summary": dict(diag) if diag else None,
    }

# ── Staff first-time setup helpers ───────────────────────────────────────────
def staff_account_ready(role: str) -> Optional[Dict]:
    """The staff account only if its owner completed first-time setup."""
    acct = get_staff_account(role)
    return acct if acct and acct.get("setup_done") else None

def staff_username_taken(username: str, except_role: str = "") -> bool:
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT role FROM staff_accounts WHERE lower(username)=lower(%s) AND role<>%s",
              (username.strip(), except_role))
    row = c.fetchone(); conn.close()
    return bool(row)

def create_staff_account(role: str, username: str, password_hash: str, email: str) -> bool:
    """Creates the account once. Returns False if it was already set up."""
    if role not in {"admin", "pharmacy"}:
        raise ValueError("Unsupported staff role.")
    conn = get_conn(); c = conn.cursor()
    c.execute(
        """INSERT INTO staff_accounts(role, username, password_hash, recovery_email, setup_done)
           VALUES(%s,%s,%s,%s,1)
           ON CONFLICT(role) DO UPDATE SET
             username=excluded.username, password_hash=excluded.password_hash,
             recovery_email=excluded.recovery_email, setup_done=1,
             updated_at=CURRENT_TIMESTAMP
           WHERE staff_accounts.setup_done=0""",
        (role, username.strip(), password_hash, email.strip().casefold()),
    )
    created = c.rowcount == 1
    conn.commit(); conn.close()
    return created

def get_staff_otp(role: str) -> Optional[Dict]:
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT * FROM staff_otps WHERE role=%s", (role,))
    row = c.fetchone(); conn.close()
    return dict(row) if row else None

def save_staff_otp(role: str, code_hash: str, expires_at, now, window_start, sent_in_window: int):
    conn = get_conn(); c = conn.cursor()
    c.execute(
        """INSERT INTO staff_otps(role, code_hash, expires_at, attempts, last_sent_at, window_start, sent_in_window)
           VALUES(%s,%s,%s,0,%s,%s,%s)
           ON CONFLICT(role) DO UPDATE SET code_hash=excluded.code_hash,
             expires_at=excluded.expires_at, attempts=0, last_sent_at=excluded.last_sent_at,
             window_start=excluded.window_start, sent_in_window=excluded.sent_in_window""",
        (role, code_hash, expires_at, now, window_start, sent_in_window),
    )
    conn.commit(); conn.close()

def bump_staff_otp_attempts(role: str):
    conn = get_conn(); c = conn.cursor()
    c.execute("UPDATE staff_otps SET attempts=attempts+1 WHERE role=%s", (role,))
    conn.commit(); conn.close()

def expire_staff_otp(role: str):
    conn = get_conn(); c = conn.cursor()
    c.execute("UPDATE staff_otps SET expires_at=%s WHERE role=%s", (datetime(2000, 1, 1), role))
    conn.commit(); conn.close()
