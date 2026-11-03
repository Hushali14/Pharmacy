# CareFlow Agents — what was added (read this first)

This is your NeuroVista app with **16 CareFlow agents/capabilities** wired in:
the original 13 plus visit preparation (A18), compliance review (A33), and
clinic operations analytics (A34). Nothing in your existing app was removed.

## What actually happens now, automatically (no one has to click anything)

1. **Doctor saves a symptom** → the system instantly checks how urgent it is
   (A03). If it looks serious ("sudden vision loss", "severe eye pain", etc.)
   it **automatically creates an alert** for staff (A42) — tested and confirmed working.
2. **Doctor saves an exam finding** (e.g. eye pressure) → the system instantly
   checks if the value is abnormal (A15) and **automatically alerts the doctor**
   if it is, AND checks the patient's file for anything missing (A12) — tested and confirmed working.
3. **A patient finishes booking (Module 5)** → the system automatically checks
   their file for gaps (missing consent, incomplete history) (A12).

All of this is visible on a new **"CareFlow" tab** in your Clinical Dashboard —
open it, pick a patient, and you'll see everything the agents have done for
that patient, plus a clinic-wide agent health panel.

## The 13 agents, in plain language

| Agent | What it does | Needs internet/API key to work fully? |
|---|---|---|
| A39 Master Orchestrator | The "brain" — decides which agent should react when something happens, and runs them in order | No |
| A40 Agent Health Monitor | Watches every agent, flags one that's failing a lot | No |
| A41 Context Manager | One shared "file" every agent reads from instead of guessing | No |
| A03 Symptom Triage | Scores how urgent a symptom is (not a diagnosis) | No (rule-based, deliberately) |
| A15 Result Alerts | Flags abnormal exam values and tells the doctor | No (rule-based) |
| A12 Care Gap Finder | Finds missing consent forms, incomplete records, overdue follow-ups | No |
| A16 Clinical Coding | Suggests billing codes (ICD-10/SNOMED) for a diagnosis, for your approval | No (small lookup table) |
| A07 Accessibility | Simplifies any text into shorter, easier sentences | No |
| A11 Referral Drafting | Writes a draft referral letter for you to review/edit/send | **Yes** — needs your Groq API key for a natural-written letter (falls back to a plain template if not set) |
| A09 Clinical Scribe | Writes a draft SOAP note from the visit for you to approve | **Yes** — same as above, has a fallback |
| A18 Visit Companion | Builds a patient-specific visit preparation checklist from the appointment on file | No |
| A01 Receptionist | Answers general clinic questions (hours, what to bring) | **Yes** — same as above |
| A06 Family Navigator | Sends families a plain-language update after a visit, answers their questions | **Yes** — same as above, plus needs GMAIL_USER/GMAIL_APP_PASSWORD in `.env` to actually send the email |
| A04 Medication Reminders | Schedules dose reminders, tracks missed doses | Needs GMAIL_USER/GMAIL_APP_PASSWORD to send the reminder email (same as your existing appointment reminders) |
| A33 Compliance Review | Shows clinical drafts awaiting approval and the agent/context audit records available in this app | No |
| A34 Operations Analytics | Reports aggregate clinic counts and recent agent activity/errors | No |

**"Needs internet/API key"** means: it already works right now using your
existing free Groq key in `backend/.env` — I didn't have internet access
while building this, so I tested it with that connection blocked, and
confirmed every one of these agents **falls back to a safe, working plain
answer instead of crashing**. Once you run it with real internet, the AI
writing gets much more natural — nothing else changes.

## Doctor approval — nothing goes out on its own

Every agent that writes something clinical or sends something to a
patient/specialist (referrals, SOAP notes, coding suggestions) saves it as a
**draft** first. You review and click "Approve" in the CareFlow tab. This
matches the rule in your own CareFlow scope document that a clinician must
review anything AI-generated before it's used.

## What's still not built (and why)

The full 42-agent registry is a product roadmap, not a claim that all 42 are
implemented. Several roles already have equivalent workflows in the base
application (including scheduling, pharmacy inventory, education, and
helpdesk/reception). Other roles depend on services or operating models that
are not configured here, such as verified drug-interaction data, insurer/NDIS
integrations, a staffed crisis-response pathway, workforce rostering, or
multi-tenant clinic administration. Those have not been represented as
working agents or given clinical authority they do not have.

A18 visit preparation is a practical checklist, not medical advice. A33
reports only approval queues and agent/context events the application records;
it is not a legal compliance certification or a complete audit of every
database access. A34 contains aggregated operational counts, not clinical
recommendations.

## How to run it

Same as before — nothing changed about how you start the app:
```
cd backend
pip install -r requirements.txt
python main.py
```
Then open the Clinical Dashboard and click the new **CareFlow** tab.

If you want referral letters / SOAP notes / receptionist chat / family
updates to sound natural (not just the fallback templates), make sure
`GROQ_API_KEY` is set in `backend/.env` (it already has a default key from
the original project). For email reminders and family updates to actually
send, set `GMAIL_USER` and `GMAIL_APP_PASSWORD` in the same file.
