"""
Pharmacy module — data layer.

Works on both backends the project supports (SQLite file on the clinic laptop,
or Postgres/Supabase when DATABASE_URL is set). Everything uses '%s'
placeholders like the rest of the code base (models/database.py translates
them for SQLite).

Design rules that matter for safety / correctness:
  * Stock is tracked per BATCH (batch no + expiry), never as one loose number.
  * Dispensing is ONE transaction: stock deduction, stock ledger rows, the
    prescription-item status and the receipt are all committed together or
    not at all. Stock can never go negative (conditional UPDATE).
  * Expired batches are never dispensed; the batch that expires first is used
    first (FEFO).
  * Every stock change writes a row to stock_movements (an audit ledger).
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from models.database import get_conn, is_postgres, _insert_id

# India has no daylight saving, so a fixed offset is exact and avoids needing a
# tz database on Windows laptops.
IST = timezone(timedelta(hours=5, minutes=30))


def now_ist() -> datetime:
    return datetime.now(IST).replace(tzinfo=None)


def now_str() -> str:
    return now_ist().isoformat(sep=" ", timespec="seconds")


def today_str() -> str:
    return now_ist().date().isoformat()


class PharmacyError(Exception):
    """A problem the pharmacist/doctor should be told about (HTTP 400)."""


def _d(row) -> Optional[Dict[str, Any]]:
    return dict(row) if row is not None else None


def _rows(cur) -> List[Dict[str, Any]]:
    return [dict(r) for r in cur.fetchall()]


# ═════════════════════════════════════════════════════════════════════════════
# Schema
# ═════════════════════════════════════════════════════════════════════════════

def init_pharmacy_db() -> None:
    pk = "BIGSERIAL PRIMARY KEY" if is_postgres() else "INTEGER PRIMARY KEY AUTOINCREMENT"
    real = "DOUBLE PRECISION" if is_postgres() else "REAL"
    conn = get_conn()
    c = conn.cursor()
    ddl = [
        f"""CREATE TABLE IF NOT EXISTS medicines (
            id            {pk},
            brand         TEXT NOT NULL,
            company       TEXT NOT NULL DEFAULT '',
            composition   TEXT NOT NULL DEFAULT '',
            comp_key      TEXT NOT NULL DEFAULT '',
            category      TEXT NOT NULL DEFAULT '',
            form          TEXT NOT NULL DEFAULT '',
            pack          TEXT NOT NULL DEFAULT '',
            mrp           {real},
            ptr           {real},
            kind          TEXT NOT NULL DEFAULT 'brand',
            clinic_only   INTEGER NOT NULL DEFAULT 0,
            reorder_level INTEGER NOT NULL DEFAULT 3,
            notes         TEXT NOT NULL DEFAULT '',
            source        TEXT NOT NULL DEFAULT '',
            active        INTEGER NOT NULL DEFAULT 1,
            created_at    TEXT NOT NULL,
            updated_at    TEXT NOT NULL,
            UNIQUE(brand, company, pack)
        )""",
        f"""CREATE TABLE IF NOT EXISTS stock_batches (
            id             {pk},
            medicine_id    INTEGER NOT NULL,
            batch_no       TEXT NOT NULL DEFAULT '',
            expiry_date    TEXT NOT NULL,
            qty_received   INTEGER NOT NULL,
            qty_remaining  INTEGER NOT NULL,
            purchase_price {real},
            mrp            {real},
            supplier       TEXT NOT NULL DEFAULT '',
            received_at    TEXT NOT NULL,
            received_by    TEXT NOT NULL DEFAULT '',
            note           TEXT NOT NULL DEFAULT '',
            FOREIGN KEY(medicine_id) REFERENCES medicines(id)
        )""",
        f"""CREATE TABLE IF NOT EXISTS stock_movements (
            id           {pk},
            medicine_id  INTEGER NOT NULL,
            batch_id     INTEGER,
            mtype        TEXT NOT NULL,
            qty          INTEGER NOT NULL,
            reason       TEXT NOT NULL DEFAULT '',
            reference    TEXT NOT NULL DEFAULT '',
            staff        TEXT NOT NULL DEFAULT '',
            created_at   TEXT NOT NULL,
            FOREIGN KEY(medicine_id) REFERENCES medicines(id)
        )""",
        f"""CREATE TABLE IF NOT EXISTS prescriptions (
            id           {pk},
            rx_no        TEXT NOT NULL UNIQUE,
            patient_id   INTEGER NOT NULL,
            doctor_name  TEXT NOT NULL DEFAULT '',
            notes        TEXT NOT NULL DEFAULT '',
            status       TEXT NOT NULL DEFAULT 'issued',
            issued_at    TEXT NOT NULL,
            valid_until  TEXT NOT NULL,
            cancelled_at TEXT,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""",
        f"""CREATE TABLE IF NOT EXISTS prescription_items (
            id                    {pk},
            rx_id                 INTEGER NOT NULL,
            medicine_id           INTEGER,
            drug_name             TEXT NOT NULL,
            route                 TEXT NOT NULL DEFAULT '',
            dose                  TEXT NOT NULL DEFAULT '',
            frequency             TEXT NOT NULL DEFAULT '',
            times_per_day         INTEGER NOT NULL DEFAULT 1,
            duration_days         INTEGER NOT NULL DEFAULT 0,
            qty                   INTEGER NOT NULL DEFAULT 1,
            instructions          TEXT NOT NULL DEFAULT '',
            no_substitution       INTEGER NOT NULL DEFAULT 0,
            status                TEXT NOT NULL DEFAULT 'pending',
            status_note           TEXT NOT NULL DEFAULT '',
            dispensed_medicine_id INTEGER,
            dispensed_qty         INTEGER NOT NULL DEFAULT 0,
            dispensed_at          TEXT,
            FOREIGN KEY(rx_id) REFERENCES prescriptions(id)
        )""",
        f"""CREATE TABLE IF NOT EXISTS dispensings (
            id           {pk},
            rx_id        INTEGER NOT NULL,
            patient_id   INTEGER NOT NULL,
            staff        TEXT NOT NULL DEFAULT '',
            dispensed_at TEXT NOT NULL,
            total        {real} NOT NULL DEFAULT 0,
            payment_mode TEXT NOT NULL DEFAULT 'Cash',
            rx_verified  INTEGER NOT NULL DEFAULT 0,
            note         TEXT NOT NULL DEFAULT '',
            FOREIGN KEY(rx_id) REFERENCES prescriptions(id)
        )""",
        f"""CREATE TABLE IF NOT EXISTS dispensing_items (
            id            {pk},
            dispensing_id INTEGER NOT NULL,
            rx_item_id    INTEGER NOT NULL,
            medicine_id   INTEGER NOT NULL,
            batch_id      INTEGER NOT NULL,
            medicine_name TEXT NOT NULL DEFAULT '',
            batch_no      TEXT NOT NULL DEFAULT '',
            expiry_date   TEXT NOT NULL DEFAULT '',
            qty           INTEGER NOT NULL,
            unit_price    {real} NOT NULL DEFAULT 0,
            line_total    {real} NOT NULL DEFAULT 0,
            substituted   INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY(dispensing_id) REFERENCES dispensings(id)
        )""",
        f"""CREATE TABLE IF NOT EXISTS patient_notifications (
            id          {pk},
            patient_id  INTEGER NOT NULL,
            kind        TEXT NOT NULL DEFAULT 'info',
            title       TEXT NOT NULL,
            body        TEXT NOT NULL DEFAULT '',
            rx_id       INTEGER,
            created_at  TEXT NOT NULL,
            read_at     TEXT,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""",
        "CREATE INDEX IF NOT EXISTS idx_batches_med ON stock_batches(medicine_id)",
        "CREATE INDEX IF NOT EXISTS idx_moves_med ON stock_movements(medicine_id)",
        "CREATE INDEX IF NOT EXISTS idx_rx_patient ON prescriptions(patient_id)",
        "CREATE INDEX IF NOT EXISTS idx_rx_status ON prescriptions(status)",
        "CREATE INDEX IF NOT EXISTS idx_rxitems_rx ON prescription_items(rx_id)",
        "CREATE INDEX IF NOT EXISTS idx_notif_patient ON patient_notifications(patient_id)",
    ]
    for stmt in ddl:
        c.execute(stmt)
    conn.commit()
    conn.close()
    seed_medicines_if_empty()


# ═════════════════════════════════════════════════════════════════════════════
# Medicine catalogue
# ═════════════════════════════════════════════════════════════════════════════

def _form_group(form: str) -> str:
    f = (form or "").lower()
    if "ointment" in f:
        return "ointment"
    if "gel" in f:
        return "gel"
    if "inject" in f:
        return "injection"
    if any(w in f for w in ("tablet", "capsule", "oral", "supplement")):
        return "oral"
    return "drops"


def comp_key(composition: str, form: str = "") -> str:
    """Normalised 'same salt + same strength + same form' key used to offer
    brand substitutes. Deliberately conservative: if two compositions are written
    differently enough that we can't be sure, they do NOT get the same key
    (no substitute is offered rather than a wrong one)."""
    s = (composition or "").lower()
    if not re.search(r"\d", s):
        return ""  # no strength written -> never auto-match
    s = re.sub(r"\(\s*cmc\s*\)", "", s)
    s = re.sub(r"\(?\s*ophthalmic\s+(suspension|solution)\s*\)?", " ", s)
    s = re.sub(r"\boph(thal)?\s+(susp(ension)?|sol(ution)?|oint(ment)?)\b", " ", s)
    s = re.sub(r"w\s*/\s*[vw]", "", s)
    s = s.replace(" and ", "+")
    parts = [re.sub(r"[^a-z0-9.%]", "", p) for p in s.split("+")]
    parts = sorted(p for p in parts if p)
    return "+".join(parts) + "|" + _form_group(form)


def med_display(m: Dict[str, Any]) -> str:
    return f"{m.get('brand', '')} {m.get('pack', '')}".strip()


def _seed_path() -> str:
    return os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "medicines_seed.json")


def seed_medicines_if_empty() -> int:
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT COUNT(*) AS n FROM medicines")
    n = dict(c.fetchone())["n"]
    conn.close()
    if n:
        return 0
    path = _seed_path()
    if not os.path.exists(path):
        print("⚠️  medicines_seed.json not found — medicine catalogue starts empty")
        return 0
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    res = import_medicines(rows)
    print(f"💊 Medicine catalogue loaded: {res['added']} medicines")
    return res["added"]


def import_medicines(rows: List[Dict[str, Any]]) -> Dict[str, int]:
    """Insert new medicines / update existing ones (matched on brand+company+pack).
    Never touches stock. Used for the first-run seed and for CSV price-list imports."""
    conn = get_conn()
    c = conn.cursor()
    added = updated = skipped = 0
    ts = now_str()
    for r in rows:
        brand = str(r.get("brand") or "").strip()
        if not brand:
            skipped += 1
            continue
        company = str(r.get("company") or "").strip()
        pack = str(r.get("pack") or "").strip()
        comp = str(r.get("composition") or "").strip()
        form = str(r.get("form") or "").strip()
        mrp = _num(r.get("mrp"))
        ptr = _num(r.get("ptr"))
        c.execute("SELECT id, mrp FROM medicines WHERE brand=%s AND company=%s AND pack=%s", (brand, company, pack))
        ex = c.fetchone()
        if ex:
            ex = dict(ex)
            c.execute(
                """UPDATE medicines SET composition=%s, comp_key=%s, category=%s, form=%s,
                          mrp=%s, ptr=%s, updated_at=%s WHERE id=%s""",
                (comp or "", comp_key(comp, form), str(r.get("category") or ""), form,
                 mrp if mrp is not None else ex["mrp"], ptr, ts, ex["id"]))
            updated += 1
        else:
            c.execute(
                """INSERT INTO medicines(brand, company, composition, comp_key, category, form, pack, mrp, ptr,
                                         kind, clinic_only, notes, source, created_at, updated_at)
                   VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (brand, company, comp, comp_key(comp, form), str(r.get("category") or ""), form, pack, mrp, ptr,
                 str(r.get("kind") or "brand"), 1 if r.get("clinic_only") else 0,
                 str(r.get("notes") or ""), str(r.get("source") or ""), ts, ts))
            added += 1
    conn.commit()
    conn.close()
    return {"added": added, "updated": updated, "skipped": skipped}


def _num(v) -> Optional[float]:
    if v is None or v == "":
        return None
    try:
        f = float(str(v).replace(",", "").replace("₹", "").strip())
    except ValueError:
        return None
    return round(f, 2) if f >= 0 else None


_STOCK_SELECT = """
SELECT m.*,
       COALESCE(SUM(CASE WHEN b.qty_remaining > 0 AND b.expiry_date >= %s THEN b.qty_remaining ELSE 0 END), 0) AS stock,
       COALESCE(SUM(CASE WHEN b.qty_remaining > 0 AND b.expiry_date <  %s THEN b.qty_remaining ELSE 0 END), 0) AS expired_qty,
       MIN(CASE WHEN b.qty_remaining > 0 AND b.expiry_date >= %s THEN b.expiry_date END) AS next_expiry,
       COUNT(b.id) AS batch_count
FROM medicines m
LEFT JOIN stock_batches b ON b.medicine_id = m.id
"""


def list_medicines(q: str = "", category: str = "", company: str = "", stock: str = "all",
                   dispensable_only: bool = False, include_inactive: bool = False,
                   limit: int = 200, offset: int = 0) -> Dict[str, Any]:
    today = today_str()
    soon = (now_ist().date() + timedelta(days=90)).isoformat()
    where, params = [], []
    if not include_inactive:
        where.append("m.active = 1")
    if dispensable_only:
        where.append("m.clinic_only = 0")
    if category:
        where.append("m.category = %s")
        params.append(category)
    if company:
        where.append("m.company = %s")
        params.append(company)
    for tok in [t for t in re.split(r"\s+", q.strip().lower()) if t][:5]:
        like = f"%{tok}%"
        where.append("(LOWER(m.brand) LIKE %s OR LOWER(m.composition) LIKE %s OR LOWER(m.company) LIKE %s OR LOWER(m.category) LIKE %s)")
        params += [like, like, like, like]
    inner = _STOCK_SELECT + (" WHERE " + " AND ".join(where) if where else "") + " GROUP BY m.id"
    outer, oparams = [], []
    if stock == "in":
        outer.append("t.stock > 0")
    elif stock == "out":
        outer.append("t.stock <= 0")
    elif stock == "low":
        outer.append("t.batch_count > 0 AND t.stock > 0 AND t.stock <= t.reorder_level")
    elif stock == "stocked":
        outer.append("t.batch_count > 0")
    elif stock == "empty_stocked":
        outer.append("t.batch_count > 0 AND t.stock <= 0")
    elif stock == "expiring":
        outer.append("t.next_expiry IS NOT NULL AND t.next_expiry <= %s")
        oparams.append(soon)
    elif stock == "expired":
        outer.append("t.expired_qty > 0")
    owhere = (" WHERE " + " AND ".join(outer)) if outer else ""
    base_params = [today, today, today] + params + oparams
    conn = get_conn()
    c = conn.cursor()
    c.execute(f"SELECT COUNT(*) AS n FROM ({inner}) t{owhere}", base_params)
    total = dict(c.fetchone())["n"]
    c.execute(f"SELECT t.* FROM ({inner}) t{owhere} ORDER BY LOWER(t.brand), t.pack LIMIT %s OFFSET %s",
              base_params + [int(limit), int(offset)])
    rows = _rows(c)
    conn.close()
    for r in rows:
        r["display"] = med_display(r)
    return {"total": total, "items": rows}


def get_medicine(med_id: int) -> Optional[Dict[str, Any]]:
    today = today_str()
    conn = get_conn()
    c = conn.cursor()
    c.execute(_STOCK_SELECT + " WHERE m.id = %s GROUP BY m.id", (today, today, today, med_id))
    row = _d(c.fetchone())
    conn.close()
    if row:
        row["display"] = med_display(row)
    return row


def catalogue_meta() -> Dict[str, List[str]]:
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT DISTINCT category AS v FROM medicines WHERE active=1 AND category <> '' ORDER BY category")
    cats = [dict(r)["v"] for r in c.fetchall()]
    c.execute("SELECT DISTINCT company AS v FROM medicines WHERE active=1 AND company <> '' ORDER BY company")
    comps = [dict(r)["v"] for r in c.fetchall()]
    conn.close()
    return {"categories": cats, "companies": comps}


def create_medicine(d: Dict[str, Any]) -> int:
    brand = str(d.get("brand") or "").strip()
    if not brand:
        raise PharmacyError("Medicine name is required.")
    company = str(d.get("company") or "").strip()
    pack = str(d.get("pack") or "").strip()
    comp = str(d.get("composition") or "").strip()
    form = str(d.get("form") or "").strip()
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT id FROM medicines WHERE brand=%s AND company=%s AND pack=%s", (brand, company, pack))
    if c.fetchone():
        conn.close()
        raise PharmacyError("This medicine (same name, company and pack) is already in the catalogue.")
    ts = now_str()
    mid = _insert_id(
        c,
        """INSERT INTO medicines(brand, company, composition, comp_key, category, form, pack, mrp, ptr, kind,
                                clinic_only, reorder_level, notes, source, created_at, updated_at)
           VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (brand, company, comp, comp_key(comp, form), str(d.get("category") or ""), form, pack,
         _num(d.get("mrp")), _num(d.get("ptr")), str(d.get("kind") or "brand"),
         1 if d.get("clinic_only") else 0, int(d.get("reorder_level") or 3),
         str(d.get("notes") or ""), "Added manually", ts, ts))
    conn.commit()
    conn.close()
    return mid


def update_medicine(med_id: int, d: Dict[str, Any]) -> None:
    cur = get_medicine(med_id)
    if not cur:
        raise PharmacyError("Medicine not found.")
    merged = {**cur, **{k: v for k, v in d.items() if v is not None}}
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """UPDATE medicines SET brand=%s, company=%s, composition=%s, comp_key=%s, category=%s, form=%s, pack=%s,
                  mrp=%s, ptr=%s, clinic_only=%s, reorder_level=%s, notes=%s, active=%s, updated_at=%s WHERE id=%s""",
        (str(merged["brand"]).strip(), str(merged["company"] or "").strip(), str(merged["composition"] or "").strip(),
         comp_key(str(merged["composition"] or ""), str(merged["form"] or "")), str(merged["category"] or ""),
         str(merged["form"] or ""), str(merged["pack"] or "").strip(), _num(merged["mrp"]), _num(merged["ptr"]),
         1 if merged["clinic_only"] else 0, max(0, int(merged["reorder_level"] or 0)), str(merged["notes"] or ""),
         1 if merged["active"] else 0, now_str(), med_id))
    conn.commit()
    conn.close()


def _attach_price(rows: List[Dict[str, Any]]) -> None:
    """unit_price = price of the batch that would be sold first (earliest non-expired), else the catalogue MRP."""
    if not rows:
        return
    conn = get_conn()
    c = conn.cursor()
    for r in rows:
        c.execute("SELECT mrp FROM stock_batches WHERE medicine_id=%s AND qty_remaining>0 AND expiry_date>=%s "
                  "ORDER BY expiry_date ASC, id ASC LIMIT 1", (r["id"], today_str()))
        b = c.fetchone()
        b = dict(b) if b else None
        r["unit_price"] = b["mrp"] if b and b["mrp"] is not None else r.get("mrp")
    conn.close()


def get_alternatives(med_id: int) -> List[Dict[str, Any]]:
    m = get_medicine(med_id)
    if not m or not m["comp_key"]:
        return []
    today = today_str()
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        _STOCK_SELECT + " WHERE m.comp_key = %s AND m.id <> %s AND m.active = 1 AND m.clinic_only = 0 GROUP BY m.id",
        (today, today, today, m["comp_key"], med_id))
    rows = _rows(c)
    conn.close()
    for r in rows:
        r["display"] = med_display(r)
    rows.sort(key=lambda r: (-int(r["stock"] > 0), -r["stock"], r["display"].lower()))
    _attach_price(rows)
    return rows


# ═════════════════════════════════════════════════════════════════════════════
# Stock in / out
# ═════════════════════════════════════════════════════════════════════════════

def _expiry_from_month(value: str) -> str:
    """'2027-03' -> '2027-03-31'. Also accepts a full YYYY-MM-DD date."""
    v = (value or "").strip()
    m = re.fullmatch(r"(\d{4})-(\d{2})", v)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
        if not 1 <= mo <= 12:
            raise PharmacyError("Expiry month is not valid.")
        nxt = datetime(y + (mo == 12), (mo % 12) + 1, 1)
        return (nxt - timedelta(days=1)).date().isoformat()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        try:
            datetime.strptime(v, "%Y-%m-%d")
        except ValueError:
            raise PharmacyError("Expiry date is not valid.")
        return v
    raise PharmacyError("Enter the expiry as month and year, e.g. 2027-03.")


def receive_stock(med_id: int, batch_no: str, expiry: str, qty: int, purchase_price: Any, mrp: Any,
                  supplier: str, note: str, staff: str) -> Dict[str, Any]:
    qty = int(qty)
    if qty <= 0 or qty > 100000:
        raise PharmacyError("Quantity must be a whole number greater than zero.")
    exp = _expiry_from_month(expiry)
    if exp < today_str():
        raise PharmacyError("This batch is already expired — it cannot be added to stock.")
    m = get_medicine(med_id)
    if not m or not m["active"]:
        raise PharmacyError("Medicine not found.")
    price = _num(mrp)
    if price is None:
        price = m["mrp"]
    if price is None:
        raise PharmacyError(f"{m['display']} has no price yet — enter the MRP printed on the pack.")
    conn = get_conn()
    try:
        c = conn.cursor()
        ts = now_str()
        bid = _insert_id(
            c,
            """INSERT INTO stock_batches(medicine_id, batch_no, expiry_date, qty_received, qty_remaining,
                                         purchase_price, mrp, supplier, received_at, received_by, note)
               VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (med_id, (batch_no or "").strip(), exp, qty, qty, _num(purchase_price), price,
             (supplier or "").strip(), ts, staff, (note or "").strip()))
        c.execute(
            """INSERT INTO stock_movements(medicine_id, batch_id, mtype, qty, reason, reference, staff, created_at)
               VALUES(%s,%s,'receive',%s,%s,%s,%s,%s)""",
            (med_id, bid, qty, (supplier or "Stock received").strip() or "Stock received", (batch_no or "").strip(), staff, ts))
        price_changed = m["mrp"] is None or abs(float(m["mrp"]) - price) > 0.001
        if price_changed:
            c.execute("UPDATE medicines SET mrp=%s, updated_at=%s WHERE id=%s", (price, ts, med_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"batch_id": bid, "price_updated": price_changed, "mrp": price}


ADJUST_REASONS = {"expired", "damaged", "lost", "returned_to_supplier", "count_correction", "found"}


def adjust_stock(batch_id: int, qty: int, direction: str, reason: str, note: str, staff: str) -> Dict[str, Any]:
    qty = int(qty)
    if qty <= 0:
        raise PharmacyError("Quantity must be greater than zero.")
    if direction not in ("remove", "add"):
        raise PharmacyError("Choose whether to add or remove stock.")
    if reason not in ADJUST_REASONS:
        raise PharmacyError("Choose a reason for this stock change.")
    conn = get_conn()
    try:
        c = conn.cursor()
        c.execute("SELECT * FROM stock_batches WHERE id=%s", (batch_id,))
        b = _d(c.fetchone())
        if not b:
            raise PharmacyError("Batch not found.")
        if direction == "remove":
            c.execute("UPDATE stock_batches SET qty_remaining = qty_remaining - %s WHERE id=%s AND qty_remaining >= %s",
                      (qty, batch_id, qty))
            if c.rowcount != 1:
                raise PharmacyError(f"Only {b['qty_remaining']} left in this batch — cannot remove {qty}.")
            signed = -qty
        else:
            c.execute("UPDATE stock_batches SET qty_remaining = qty_remaining + %s WHERE id=%s", (qty, batch_id))
            signed = qty
        c.execute(
            """INSERT INTO stock_movements(medicine_id, batch_id, mtype, qty, reason, reference, staff, created_at)
               VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""",
            (b["medicine_id"], batch_id, "adjust_add" if signed > 0 else "adjust_remove", signed,
             reason, (note or "").strip(), staff, now_str()))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"ok": True}


def list_batches(med_id: int, include_empty: bool = False) -> List[Dict[str, Any]]:
    conn = get_conn()
    c = conn.cursor()
    sql = "SELECT * FROM stock_batches WHERE medicine_id=%s"
    if not include_empty:
        sql += " AND qty_remaining > 0"
    c.execute(sql + " ORDER BY expiry_date ASC, id ASC", (med_id,))
    rows = _rows(c)
    conn.close()
    today = today_str()
    soon = (now_ist().date() + timedelta(days=90)).isoformat()
    for r in rows:
        r["expired"] = r["expiry_date"] < today
        r["expiring_soon"] = (not r["expired"]) and r["expiry_date"] <= soon
    return rows


def list_movements(med_id: Optional[int] = None, mtype: str = "", limit: int = 200) -> List[Dict[str, Any]]:
    where, params = [], []
    if med_id:
        where.append("s.medicine_id = %s")
        params.append(med_id)
    if mtype:
        where.append("s.mtype = %s")
        params.append(mtype)
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """SELECT s.*, m.brand, m.pack, b.batch_no FROM stock_movements s
           JOIN medicines m ON m.id = s.medicine_id
           LEFT JOIN stock_batches b ON b.id = s.batch_id"""
        + (" WHERE " + " AND ".join(where) if where else "")
        + " ORDER BY s.id DESC LIMIT %s", params + [int(limit)])
    rows = _rows(c)
    conn.close()
    for r in rows:
        r["display"] = f"{r['brand']} {r['pack']}".strip()
    return rows


def stock_export_rows() -> List[Dict[str, Any]]:
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """SELECT m.brand, m.pack, m.company, m.composition, m.category, b.batch_no, b.expiry_date,
                  b.qty_remaining, b.mrp, b.purchase_price, b.supplier
           FROM stock_batches b JOIN medicines m ON m.id = b.medicine_id
           WHERE b.qty_remaining > 0 ORDER BY LOWER(m.brand), b.expiry_date""")
    rows = _rows(c)
    conn.close()
    return rows


# ═════════════════════════════════════════════════════════════════════════════
# Patients (pharmacy sees the minimum it needs)
# ═════════════════════════════════════════════════════════════════════════════

def _patient_public(p: Dict[str, Any]) -> Dict[str, Any]:
    phone = str(p.get("phone") or "")
    return {
        "id": p["id"],
        "name": p.get("child_name") or "",
        "age_years": p.get("child_age_years"),
        "age_months": p.get("child_age_months"),
        "sex": p.get("child_sex") or "",
        "guardian_name": p.get("guardian_name") or "",
        "phone_last4": phone[-4:] if phone else "",
    }


def search_patients(q: str, limit: int = 15) -> List[Dict[str, Any]]:
    q = (q or "").strip().lower()
    if len(q) < 2:
        return []
    like = f"%{q}%"
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """SELECT p.*,
             (SELECT COUNT(*) FROM prescriptions r WHERE r.patient_id = p.id
                AND r.status IN ('issued','partial') AND r.valid_until >= %s) AS pending_rx
           FROM patients p
           WHERE LOWER(p.child_name) LIKE %s OR LOWER(p.guardian_name) LIKE %s OR p.phone LIKE %s
                 OR CAST(p.id AS TEXT) = %s OR LOWER(COALESCE(p.mr_no, '')) = %s
           ORDER BY pending_rx DESC, p.id DESC LIMIT %s""",
        (today_str(), like, like, like, q, q, int(limit)))
    out = []
    for r in c.fetchall():
        r = dict(r)
        pub = _patient_public(r)
        pub["pending_rx"] = r["pending_rx"]
        out.append(pub)
    conn.close()
    return out


def get_patient_public(patient_id: int) -> Optional[Dict[str, Any]]:
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM patients WHERE id=%s", (patient_id,))
    row = _d(c.fetchone())
    conn.close()
    return _patient_public(row) if row else None


# ═════════════════════════════════════════════════════════════════════════════
# Prescriptions
# ═════════════════════════════════════════════════════════════════════════════

FREQUENCY_TIMES = {
    "once daily": 1, "twice daily": 2, "three times daily": 3, "four times daily": 4,
    "at bedtime": 1, "every 2 hours": 12, "every 4 hours": 6, "as needed": 1, "as directed": 1,
}


def _clip(v: Any, n: int) -> str:
    return str(v or "").strip()[:n]


def create_prescription(patient_id: int, doctor_name: str, items: List[Dict[str, Any]], notes: str,
                        valid_days: int = 30) -> Dict[str, Any]:
    if not items:
        raise PharmacyError("Add at least one medicine to the prescription.")
    if len(items) > 25:
        raise PharmacyError("A prescription can have at most 25 medicines.")
    valid_days = max(1, min(int(valid_days or 30), 180))
    conn = get_conn()
    try:
        c = conn.cursor()
        c.execute("SELECT id FROM patients WHERE id=%s", (patient_id,))
        if not c.fetchone():
            raise PharmacyError("Patient not found.")

        clean_items = []
        for i, it in enumerate(items, 1):
            med = None
            mid = it.get("medicine_id")
            if mid:
                c.execute("SELECT * FROM medicines WHERE id=%s AND active=1", (int(mid),))
                med = _d(c.fetchone())
                if not med:
                    raise PharmacyError(f"Medicine #{i} is not in the catalogue.")
                if med["clinic_only"]:
                    raise PharmacyError(f"{med_display(med)} is for clinic/theatre use only and cannot be prescribed for pharmacy dispensing.")
            name = _clip(it.get("drug_name"), 200) or (med_display(med) if med else "")
            if not name:
                raise PharmacyError(f"Medicine #{i}: choose a medicine or type its name.")
            qty = int(it.get("qty") or 1)
            if not 1 <= qty <= 50:
                raise PharmacyError(f"{name}: quantity must be between 1 and 50.")
            freq = _clip(it.get("frequency"), 80)
            times = int(it.get("times_per_day") or FREQUENCY_TIMES.get(freq.lower(), 1))
            clean_items.append((
                med["id"] if med else None, name, _clip(it.get("route"), 60), _clip(it.get("dose"), 80), freq,
                max(1, min(times, 24)), max(0, min(int(it.get("duration_days") or 0), 365)), qty,
                _clip(it.get("instructions"), 300), 1 if it.get("no_substitution") else 0))

        issued = now_ist()
        valid_until = (issued.date() + timedelta(days=valid_days)).isoformat()
        prefix = "RX-" + issued.strftime("%y%m%d") + "-"
        rx_id = rx_no = None
        for _ in range(6):
            c.execute("SELECT COUNT(*) AS n FROM prescriptions WHERE rx_no LIKE %s", (prefix + "%",))
            n = dict(c.fetchone())["n"] + 1
            rx_no = f"{prefix}{n:04d}"
            try:
                rx_id = _insert_id(
                    c,
                    """INSERT INTO prescriptions(rx_no, patient_id, doctor_name, notes, status, issued_at, valid_until)
                       VALUES(%s,%s,%s,%s,'issued',%s,%s)""",
                    (rx_no, patient_id, _clip(doctor_name, 120), _clip(notes, 500),
                     issued.isoformat(sep=" ", timespec="seconds"), valid_until))
                break
            except Exception:
                conn.rollback()  # unique clash with another counter -> try next number
                c = conn.cursor()
                c.execute("SELECT id FROM patients WHERE id=%s", (patient_id,))
        if rx_id is None:
            raise PharmacyError("Could not allocate a prescription number — please try again.")
        for it in clean_items:
            c.execute(
                """INSERT INTO prescription_items(rx_id, medicine_id, drug_name, route, dose, frequency, times_per_day,
                                                   duration_days, qty, instructions, no_substitution)
                   VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (rx_id,) + it)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"rx_id": rx_id, "rx_no": rx_no, "valid_until": valid_until}


def add_patient_notification(patient_id: int, kind: str, title: str, body: str, rx_id: Optional[int] = None) -> int:
    conn = get_conn()
    c = conn.cursor()
    nid = _insert_id(
        c, "INSERT INTO patient_notifications(patient_id, kind, title, body, rx_id, created_at) VALUES(%s,%s,%s,%s,%s,%s)",
        (patient_id, kind, title, body, rx_id, now_str()))
    conn.commit()
    conn.close()
    return nid


def _items_for(c, rx_id: int) -> List[Dict[str, Any]]:
    c.execute("SELECT * FROM prescription_items WHERE rx_id=%s ORDER BY id", (rx_id,))
    return _rows(c)


def get_prescription(rx_id: int, with_stock: bool = False) -> Optional[Dict[str, Any]]:
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM prescriptions WHERE id=%s", (rx_id,))
    rx = _d(c.fetchone())
    if not rx:
        conn.close()
        return None
    rx["items"] = _items_for(c, rx_id)
    conn.close()
    rx["patient"] = get_patient_public(rx["patient_id"])
    rx["expired"] = rx["valid_until"] < today_str()
    if with_stock:
        for it in rx["items"]:
            it["medicine"] = None
            it["alternatives"] = []
            if it["medicine_id"]:
                it["medicine"] = get_medicine(it["medicine_id"])
                _attach_price([it["medicine"]])
                if it["status"] == "pending" and not it["no_substitution"]:
                    it["alternatives"] = [a for a in get_alternatives(it["medicine_id"]) if a["stock"] > 0]
    return rx


def list_prescriptions_for_patient(patient_id: int, pending_only: bool = False) -> List[Dict[str, Any]]:
    conn = get_conn()
    c = conn.cursor()
    sql = "SELECT id FROM prescriptions WHERE patient_id=%s"
    params: List[Any] = [patient_id]
    if pending_only:
        sql += " AND status IN ('issued','partial') AND valid_until >= %s"
        params.append(today_str())
    c.execute(sql + " ORDER BY id DESC LIMIT 50", params)
    ids = [dict(r)["id"] for r in c.fetchall()]
    conn.close()
    return [get_prescription(i) for i in ids]


def pending_queue(limit: int = 100) -> List[Dict[str, Any]]:
    """Everything waiting at the counter, oldest first."""
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """SELECT r.id, r.rx_no, r.issued_at, r.doctor_name, r.status, r.patient_id,
                  p.child_name, p.child_age_years, p.guardian_name,
                  (SELECT COUNT(*) FROM prescription_items i WHERE i.rx_id = r.id AND i.status = 'pending') AS pending_items
           FROM prescriptions r JOIN patients p ON p.id = r.patient_id
           WHERE r.status IN ('issued','partial') AND r.valid_until >= %s
           ORDER BY r.id ASC LIMIT %s""", (today_str(), int(limit)))
    rows = _rows(c)
    conn.close()
    return rows


def cancel_prescription(rx_id: int) -> None:
    conn = get_conn()
    try:
        c = conn.cursor()
        c.execute("SELECT status, patient_id, rx_no FROM prescriptions WHERE id=%s", (rx_id,))
        rx = _d(c.fetchone())
        if not rx:
            raise PharmacyError("Prescription not found.")
        if rx["status"] not in ("issued", "partial"):
            raise PharmacyError("Only a prescription that is still waiting at the pharmacy can be cancelled.")
        c.execute("UPDATE prescriptions SET status='cancelled', cancelled_at=%s WHERE id=%s", (now_str(), rx_id))
        c.execute("UPDATE prescription_items SET status='cancelled' WHERE rx_id=%s AND status='pending'", (rx_id,))
        c.execute(
            "INSERT INTO patient_notifications(patient_id, kind, title, body, rx_id, created_at) VALUES(%s,'rx_cancelled',%s,%s,%s,%s)",
            (rx["patient_id"], f"Prescription {rx['rx_no']} cancelled",
             "Your doctor cancelled this prescription. Please do not collect it. Contact the clinic if you have questions.",
             rx_id, now_str()))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _finish_rx_status(c, rx_id: int) -> str:
    c.execute("SELECT COUNT(*) AS n FROM prescription_items WHERE rx_id=%s AND status='pending'", (rx_id,))
    pending = dict(c.fetchone())["n"]
    c.execute("SELECT COUNT(*) AS n FROM prescription_items WHERE rx_id=%s AND status='dispensed'", (rx_id,))
    done = dict(c.fetchone())["n"]
    status = "completed" if pending == 0 else ("partial" if done else "issued")
    c.execute("UPDATE prescriptions SET status=%s WHERE id=%s", (status, rx_id))
    return status


def mark_item_unavailable(rx_id: int, item_id: int, reason: str, staff: str) -> Dict[str, Any]:
    conn = get_conn()
    try:
        c = conn.cursor()
        c.execute("SELECT status FROM prescriptions WHERE id=%s", (rx_id,))
        rx = _d(c.fetchone())
        if not rx or rx["status"] not in ("issued", "partial"):
            raise PharmacyError("This prescription is not open any more.")
        c.execute("UPDATE prescription_items SET status='unavailable', status_note=%s WHERE id=%s AND rx_id=%s AND status='pending'",
                  (_clip(reason, 200) or "Not available at pharmacy", item_id, rx_id))
        if c.rowcount != 1:
            raise PharmacyError("That medicine was already handled.")
        status = _finish_rx_status(c, rx_id)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"status": status}


# ═════════════════════════════════════════════════════════════════════════════
# Dispensing — one atomic transaction
# ═════════════════════════════════════════════════════════════════════════════

PAYMENT_MODES = {"Cash", "UPI", "Card", "Free / Clinic"}


def dispense(rx_id: int, lines: List[Dict[str, Any]], staff: str, payment_mode: str,
             rx_verified: bool, note: str = "") -> Dict[str, Any]:
    if not rx_verified:
        raise PharmacyError("Confirm that the patient has shown the prescription before dispensing.")
    if payment_mode not in PAYMENT_MODES:
        raise PharmacyError("Choose a payment mode.")
    if not lines:
        raise PharmacyError("Select at least one medicine to dispense.")
    seen = set()
    for ln in lines:
        if ln.get("item_id") in seen:
            raise PharmacyError("The same medicine was selected twice.")
        seen.add(ln.get("item_id"))

    today = today_str()
    conn = get_conn()
    try:
        c = conn.cursor()
        if not is_postgres():
            c.execute("BEGIN IMMEDIATE")  # take the write lock now: no other counter can sell the same stock
        lock = " FOR UPDATE" if is_postgres() else ""
        c.execute("SELECT * FROM prescriptions WHERE id=%s" + lock, (rx_id,))
        rx = _d(c.fetchone())
        if not rx:
            raise PharmacyError("Prescription not found.")
        if rx["status"] not in ("issued", "partial"):
            raise PharmacyError(f"This prescription is {rx['status']} and cannot be dispensed.")
        if rx["valid_until"] < today:
            raise PharmacyError("This prescription has expired — ask the doctor to issue a new one.")

        ts = now_str()
        disp_id = _insert_id(
            c, """INSERT INTO dispensings(rx_id, patient_id, staff, dispensed_at, total, payment_mode, rx_verified, note)
                  VALUES(%s,%s,%s,%s,0,%s,1,%s)""",
            (rx_id, rx["patient_id"], staff, ts, payment_mode, _clip(note, 300)))

        total = 0.0
        receipt_lines = []
        for ln in lines:
            c.execute("SELECT * FROM prescription_items WHERE id=%s AND rx_id=%s" + lock, (ln.get("item_id"), rx_id))
            it = _d(c.fetchone())
            if not it:
                raise PharmacyError("A selected medicine does not belong to this prescription.")
            if it["status"] != "pending":
                raise PharmacyError(f"{it['drug_name']} was already handled.")

            med_id = ln.get("medicine_id") or it["medicine_id"]
            if not med_id:
                raise PharmacyError(f"Choose which catalogue medicine to dispense for “{it['drug_name']}”.")
            c.execute("SELECT * FROM medicines WHERE id=%s", (int(med_id),))
            med = _d(c.fetchone())
            if not med or not med["active"]:
                raise PharmacyError("Medicine not found.")
            if med["clinic_only"]:
                raise PharmacyError(f"{med_display(med)} is clinic-use only and cannot be dispensed to a patient.")

            substituted = 0
            if it["medicine_id"] and int(med_id) != it["medicine_id"]:
                if it["no_substitution"]:
                    raise PharmacyError(f"The doctor marked {it['drug_name']} as “do not substitute”.")
                c.execute("SELECT comp_key FROM medicines WHERE id=%s", (it["medicine_id"],))
                orig = _d(c.fetchone())
                if not orig or not orig["comp_key"] or orig["comp_key"] != med["comp_key"]:
                    raise PharmacyError(f"{med_display(med)} does not have the same composition as {it['drug_name']} — it cannot be given as a substitute.")
                substituted = 1

            qty = int(ln.get("qty") or it["qty"])
            if not 1 <= qty <= it["qty"]:
                raise PharmacyError(f"{it['drug_name']}: quantity must be between 1 and {it['qty']}.")

            c.execute(
                "SELECT * FROM stock_batches WHERE medicine_id=%s AND qty_remaining > 0 AND expiry_date >= %s "
                "ORDER BY expiry_date ASC, id ASC" + lock, (med["id"], today))
            batches = _rows(c)
            available = sum(b["qty_remaining"] for b in batches)
            if available < qty:
                raise PharmacyError(f"Not enough stock for {med_display(med)}: need {qty}, have {available} (expired stock is not counted).")

            override = _num(ln.get("unit_price"))
            need = qty
            for b in batches:
                if need == 0:
                    break
                take = min(need, b["qty_remaining"])
                c.execute("UPDATE stock_batches SET qty_remaining = qty_remaining - %s WHERE id=%s AND qty_remaining >= %s",
                          (take, b["id"], take))
                if c.rowcount != 1:
                    raise PharmacyError("Stock changed while dispensing — please try again.")
                price = override if override is not None else (b["mrp"] if b["mrp"] is not None else med["mrp"])
                if price is None:
                    raise PharmacyError(f"{med_display(med)} has no price — set its MRP first.")
                line_total = round(price * take, 2)
                total += line_total
                c.execute(
                    """INSERT INTO stock_movements(medicine_id, batch_id, mtype, qty, reason, reference, staff, created_at)
                       VALUES(%s,%s,'dispense',%s,%s,%s,%s,%s)""",
                    (med["id"], b["id"], -take, "Dispensed", rx["rx_no"], staff, ts))
                c.execute(
                    """INSERT INTO dispensing_items(dispensing_id, rx_item_id, medicine_id, batch_id, medicine_name, batch_no,
                                                     expiry_date, qty, unit_price, line_total, substituted)
                       VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (disp_id, it["id"], med["id"], b["id"], med_display(med), b["batch_no"], b["expiry_date"],
                     take, price, line_total, substituted))
                receipt_lines.append({"name": med_display(med), "batch_no": b["batch_no"], "expiry_date": b["expiry_date"],
                                      "qty": take, "unit_price": price, "line_total": line_total,
                                      "substituted": bool(substituted), "prescribed": it["drug_name"]})
                need -= take

            c.execute(
                """UPDATE prescription_items SET status='dispensed', dispensed_medicine_id=%s, dispensed_qty=%s, dispensed_at=%s
                   WHERE id=%s AND status='pending'""", (med["id"], qty, ts, it["id"]))
            if c.rowcount != 1:
                raise PharmacyError(f"{it['drug_name']} was already handled.")

        total = round(total, 2)
        c.execute("UPDATE dispensings SET total=%s WHERE id=%s", (total, disp_id))
        status = _finish_rx_status(c, rx_id)
        names = ", ".join(f"{l['name']} ×{l['qty']}" for l in receipt_lines)
        c.execute(
            "INSERT INTO patient_notifications(patient_id, kind, title, body, rx_id, created_at) VALUES(%s,'dispensed',%s,%s,%s,%s)",
            (rx["patient_id"], "Medicines collected from the pharmacy",
             f"Prescription {rx['rx_no']}: {names}. Total ₹{total:.2f}." + (" Some medicines are still pending." if status == "partial" else ""),
             rx_id, ts))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"dispensing_id": disp_id, "total": total, "rx_status": status, "lines": receipt_lines}


def get_dispensing(disp_id: int) -> Optional[Dict[str, Any]]:
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM dispensings WHERE id=%s", (disp_id,))
    d = _d(c.fetchone())
    if not d:
        conn.close()
        return None
    c.execute("SELECT * FROM dispensing_items WHERE dispensing_id=%s ORDER BY id", (disp_id,))
    d["lines"] = _rows(c)
    c.execute("SELECT rx_no, doctor_name FROM prescriptions WHERE id=%s", (d["rx_id"],))
    rx = _d(c.fetchone()) or {}
    conn.close()
    d["rx_no"] = rx.get("rx_no", "")
    d["doctor_name"] = rx.get("doctor_name", "")
    d["patient"] = get_patient_public(d["patient_id"])
    return d


def list_dispensings(date_from: str = "", date_to: str = "", limit: int = 200) -> List[Dict[str, Any]]:
    where, params = [], []
    if date_from:
        where.append("d.dispensed_at >= %s")
        params.append(date_from + " 00:00:00")
    if date_to:
        where.append("d.dispensed_at <= %s")
        params.append(date_to + " 23:59:59")
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """SELECT d.*, r.rx_no, p.child_name FROM dispensings d
           JOIN prescriptions r ON r.id = d.rx_id JOIN patients p ON p.id = d.patient_id"""
        + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY d.id DESC LIMIT %s", params + [int(limit)])
    rows = _rows(c)
    conn.close()
    return rows


def summary() -> Dict[str, Any]:
    today = today_str()
    soon = (now_ist().date() + timedelta(days=90)).isoformat()
    conn = get_conn()
    c = conn.cursor()

    def one(sql, params=()):
        c.execute(sql, params)
        return list(dict(c.fetchone()).values())[0] or 0

    out = {
        "pending_rx": one("SELECT COUNT(*) FROM prescriptions WHERE status IN ('issued','partial') AND valid_until >= %s", (today,)),
        "today_dispensed": one("SELECT COUNT(*) FROM dispensings WHERE dispensed_at >= %s", (today + " 00:00:00",)),
        "today_sales": round(float(one("SELECT COALESCE(SUM(total),0) FROM dispensings WHERE dispensed_at >= %s", (today + " 00:00:00",))), 2),
        "medicines_in_catalogue": one("SELECT COUNT(*) FROM medicines WHERE active=1"),
        "medicines_in_stock": one(
            """SELECT COUNT(*) FROM (SELECT medicine_id FROM stock_batches WHERE qty_remaining > 0 AND expiry_date >= %s
               GROUP BY medicine_id) t""", (today,)),
        "expiring_90": one(
            """SELECT COUNT(DISTINCT medicine_id) FROM stock_batches
               WHERE qty_remaining > 0 AND expiry_date >= %s AND expiry_date <= %s""", (today, soon)),
        "expired_in_stock": one("SELECT COUNT(DISTINCT medicine_id) FROM stock_batches WHERE qty_remaining > 0 AND expiry_date < %s", (today,)),
    }
    out["low_stock"] = one(
        """SELECT COUNT(*) FROM (
             SELECT m.id FROM medicines m JOIN stock_batches b ON b.medicine_id = m.id
             WHERE m.active = 1
             GROUP BY m.id, m.reorder_level
             HAVING COALESCE(SUM(CASE WHEN b.qty_remaining > 0 AND b.expiry_date >= %s THEN b.qty_remaining ELSE 0 END), 0) <= m.reorder_level
           ) t""", (today,))
    conn.close()
    return out


# ═════════════════════════════════════════════════════════════════════════════
# Patient-app side (looked up by the logged-in user's patients)
# ═════════════════════════════════════════════════════════════════════════════

def patient_ids_for_user(user_id: int) -> List[int]:
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT id FROM patients WHERE user_id=%s", (user_id,))
    ids = [dict(r)["id"] for r in c.fetchall()]
    conn.close()
    return ids


def notifications_for_patients(patient_ids: List[int], limit: int = 50) -> Dict[str, Any]:
    if not patient_ids:
        return {"unread": 0, "items": []}
    ph = ",".join(["%s"] * len(patient_ids))
    conn = get_conn()
    c = conn.cursor()
    c.execute(f"SELECT n.*, p.child_name FROM patient_notifications n JOIN patients p ON p.id = n.patient_id "
              f"WHERE n.patient_id IN ({ph}) ORDER BY n.id DESC LIMIT %s", list(patient_ids) + [int(limit)])
    items = _rows(c)
    c.execute(f"SELECT COUNT(*) AS n FROM patient_notifications WHERE patient_id IN ({ph}) AND read_at IS NULL", list(patient_ids))
    unread = dict(c.fetchone())["n"]
    conn.close()
    return {"unread": unread, "items": items}


def mark_notifications_read(patient_ids: List[int], ids: Optional[List[int]] = None) -> None:
    if not patient_ids:
        return
    ph = ",".join(["%s"] * len(patient_ids))
    conn = get_conn()
    c = conn.cursor()
    sql = f"UPDATE patient_notifications SET read_at=%s WHERE read_at IS NULL AND patient_id IN ({ph})"
    params: List[Any] = [now_str()] + list(patient_ids)
    if ids:
        sql += f" AND id IN ({','.join(['%s'] * len(ids))})"
        params += [int(i) for i in ids]
    c.execute(sql, params)
    conn.commit()
    conn.close()


def prescriptions_for_patients(patient_ids: List[int]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for pid in patient_ids:
        for rx in list_prescriptions_for_patient(pid):
            rx["patient_name"] = (rx.get("patient") or {}).get("name", "")
            out.append(rx)
    out.sort(key=lambda r: r["id"], reverse=True)
    return out
