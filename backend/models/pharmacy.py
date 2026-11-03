from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Dict, List, Optional

from models.database import _insert_id as database_insert_id, get_conn, is_postgres


def _execute(cursor, query: str, params=()):
    if not is_postgres():
        query = query.replace("%s", "?")
        params = tuple(str(value) if isinstance(value, Decimal) else value for value in params)
    return cursor.execute(query, params)


def _insert_id(cursor, query: str, params=()) -> int:
    if is_postgres():
        return database_insert_id(cursor, query, params)
    _execute(cursor, query, params)
    if cursor.lastrowid is None:
        raise RuntimeError("INSERT did not return an id")
    return cursor.lastrowid


def _seed_medicine_catalog(cursor) -> None:
    catalog_path = Path(__file__).resolve().parent.parent / "data" / "pharmacy_medicine_catalog.json"
    with catalog_path.open(encoding="utf-8") as catalog_file:
        items = json.load(catalog_file)
    for item in items:
        _execute(
            cursor,
            """INSERT INTO pharmacy_medicine_catalog
               (catalog_key, medicine_name, generic_name, manufacturer, strength,
                dosage_form, pack_size, category, reference_mrp, source_file)
               VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT(catalog_key) DO UPDATE SET
                   medicine_name=excluded.medicine_name,
                   generic_name=excluded.generic_name,
                   manufacturer=excluded.manufacturer,
                   strength=excluded.strength,
                   dosage_form=excluded.dosage_form,
                   pack_size=excluded.pack_size,
                   category=excluded.category,
                   reference_mrp=excluded.reference_mrp,
                   source_file=excluded.source_file""",
            (
                item["catalog_key"], item["medicine_name"], item["generic_name"],
                item["manufacturer"], item["strength"], item["dosage_form"],
                item["pack_size"], item["category"], item["reference_mrp"],
                item["source_file"],
            ),
        )


def init_pharmacy_db() -> None:
    conn = get_conn()
    c = conn.cursor()
    if is_postgres():
        c.execute("""CREATE TABLE IF NOT EXISTS pharmacy_stock (
            id              BIGSERIAL PRIMARY KEY,
            medicine_name   TEXT NOT NULL,
            manufacturer    TEXT NOT NULL DEFAULT '',
            strength        TEXT NOT NULL DEFAULT '',
            dosage_form     TEXT NOT NULL DEFAULT '',
            batch_number    TEXT NOT NULL,
            expiry_date     TEXT NOT NULL,
            quantity        INTEGER NOT NULL CHECK(quantity >= 0),
            sale_price      NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK(sale_price >= 0),
            reorder_level   INTEGER NOT NULL DEFAULT 5 CHECK(reorder_level >= 0),
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS pharmacy_stock_movements (
            id                    BIGSERIAL PRIMARY KEY,
            stock_id              INTEGER NOT NULL,
            patient_id            INTEGER,
            movement_type         TEXT NOT NULL,
            quantity_delta        INTEGER NOT NULL CHECK(quantity_delta <> 0),
            reason                TEXT NOT NULL,
            prescription_reference TEXT NOT NULL DEFAULT '',
            supplier              TEXT NOT NULL DEFAULT '',
            supplier_invoice_ref  TEXT NOT NULL DEFAULT '',
            purchase_total        NUMERIC(12,2) NOT NULL DEFAULT 0,
            created_at            TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(stock_id) REFERENCES pharmacy_stock(id),
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS pharmacy_invoices (
            id              BIGSERIAL PRIMARY KEY,
            invoice_number  TEXT UNIQUE,
            patient_id      INTEGER NOT NULL,
            prescription_reference TEXT NOT NULL DEFAULT '',
            subtotal        NUMERIC(12,2) NOT NULL,
            discount        NUMERIC(12,2) NOT NULL DEFAULT 0,
            total            NUMERIC(12,2) NOT NULL,
            payment_method  TEXT NOT NULL,
            invoice_date    TEXT NOT NULL,
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS pharmacy_invoice_items (
            id              BIGSERIAL PRIMARY KEY,
            invoice_id      INTEGER NOT NULL,
            stock_id        INTEGER NOT NULL,
            medicine_name   TEXT NOT NULL,
            batch_number    TEXT NOT NULL,
            quantity        INTEGER NOT NULL CHECK(quantity > 0),
            unit_price      NUMERIC(12,2) NOT NULL,
            instructions    TEXT NOT NULL DEFAULT '',
            line_total      NUMERIC(12,2) NOT NULL,
            FOREIGN KEY(invoice_id) REFERENCES pharmacy_invoices(id),
            FOREIGN KEY(stock_id) REFERENCES pharmacy_stock(id)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS pharmacy_medicine_catalog (
            catalog_key     TEXT PRIMARY KEY,
            medicine_name   TEXT NOT NULL,
            generic_name    TEXT NOT NULL DEFAULT '',
            manufacturer    TEXT NOT NULL DEFAULT '',
            strength        TEXT NOT NULL DEFAULT '',
            dosage_form     TEXT NOT NULL DEFAULT '',
            pack_size       TEXT NOT NULL DEFAULT '',
            category        TEXT NOT NULL DEFAULT '',
            reference_mrp   NUMERIC(12,2),
            source_file     TEXT NOT NULL DEFAULT ''
        )""")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_pharmacy_stock_name
                     ON pharmacy_stock (LOWER(medicine_name))""")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_pharmacy_catalog_name
                     ON pharmacy_medicine_catalog (LOWER(medicine_name))""")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_pharmacy_movements_created
                     ON pharmacy_stock_movements (created_at)""")
    else:
        c.execute("""CREATE TABLE IF NOT EXISTS pharmacy_stock (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            medicine_name   TEXT NOT NULL,
            manufacturer    TEXT NOT NULL DEFAULT '',
            strength        TEXT NOT NULL DEFAULT '',
            dosage_form     TEXT NOT NULL DEFAULT '',
            batch_number    TEXT NOT NULL,
            expiry_date     TEXT NOT NULL,
            quantity        INTEGER NOT NULL CHECK(quantity >= 0),
            sale_price      NUMERIC NOT NULL DEFAULT 0 CHECK(sale_price >= 0),
            reorder_level   INTEGER NOT NULL DEFAULT 5 CHECK(reorder_level >= 0),
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS pharmacy_stock_movements (
            id                    INTEGER PRIMARY KEY AUTOINCREMENT,
            stock_id              INTEGER NOT NULL,
            patient_id            INTEGER,
            movement_type         TEXT NOT NULL,
            quantity_delta        INTEGER NOT NULL CHECK(quantity_delta <> 0),
            reason                TEXT NOT NULL,
            prescription_reference TEXT NOT NULL DEFAULT '',
            supplier              TEXT NOT NULL DEFAULT '',
            supplier_invoice_ref  TEXT NOT NULL DEFAULT '',
            purchase_total        NUMERIC NOT NULL DEFAULT 0,
            created_at            TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(stock_id) REFERENCES pharmacy_stock(id),
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS pharmacy_invoices (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_number  TEXT UNIQUE,
            patient_id      INTEGER NOT NULL,
            prescription_reference TEXT NOT NULL DEFAULT '',
            subtotal        NUMERIC NOT NULL,
            discount        NUMERIC NOT NULL DEFAULT 0,
            total            NUMERIC NOT NULL,
            payment_method  TEXT NOT NULL,
            invoice_date    TEXT NOT NULL,
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(patient_id) REFERENCES patients(id)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS pharmacy_invoice_items (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_id      INTEGER NOT NULL,
            stock_id        INTEGER NOT NULL,
            medicine_name   TEXT NOT NULL,
            batch_number    TEXT NOT NULL,
            quantity        INTEGER NOT NULL CHECK(quantity > 0),
            unit_price      NUMERIC NOT NULL,
            instructions    TEXT NOT NULL DEFAULT '',
            line_total      NUMERIC NOT NULL,
            FOREIGN KEY(invoice_id) REFERENCES pharmacy_invoices(id),
            FOREIGN KEY(stock_id) REFERENCES pharmacy_stock(id)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS pharmacy_medicine_catalog (
            catalog_key     TEXT PRIMARY KEY,
            medicine_name   TEXT NOT NULL,
            generic_name    TEXT NOT NULL DEFAULT '',
            manufacturer    TEXT NOT NULL DEFAULT '',
            strength        TEXT NOT NULL DEFAULT '',
            dosage_form     TEXT NOT NULL DEFAULT '',
            pack_size       TEXT NOT NULL DEFAULT '',
            category        TEXT NOT NULL DEFAULT '',
            reference_mrp   NUMERIC,
            source_file     TEXT NOT NULL DEFAULT ''
        )""")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_pharmacy_stock_name
                     ON pharmacy_stock (LOWER(medicine_name))""")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_pharmacy_catalog_name
                     ON pharmacy_medicine_catalog (LOWER(medicine_name))""")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_pharmacy_movements_created
                     ON pharmacy_stock_movements (created_at)""")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_pharmacy_invoice_created
                     ON pharmacy_invoices (created_at)""")
        columns = {row["name"] for row in c.execute("PRAGMA table_info(pharmacy_stock)").fetchall()}
        if "sale_price" not in columns:
            c.execute("ALTER TABLE pharmacy_stock ADD COLUMN sale_price NUMERIC NOT NULL DEFAULT 0")
        movement_columns = {row["name"] for row in c.execute("PRAGMA table_info(pharmacy_stock_movements)").fetchall()}
        if "supplier" not in movement_columns:
            c.execute("ALTER TABLE pharmacy_stock_movements ADD COLUMN supplier TEXT NOT NULL DEFAULT ''")
        if "supplier_invoice_ref" not in movement_columns:
            c.execute("ALTER TABLE pharmacy_stock_movements ADD COLUMN supplier_invoice_ref TEXT NOT NULL DEFAULT ''")
        if "purchase_total" not in movement_columns:
            c.execute("ALTER TABLE pharmacy_stock_movements ADD COLUMN purchase_total NUMERIC NOT NULL DEFAULT 0")
    if is_postgres():
        c.execute("""CREATE INDEX IF NOT EXISTS idx_pharmacy_invoice_created
                     ON pharmacy_invoices (created_at)""")
        c.execute("""ALTER TABLE pharmacy_stock
                     ADD COLUMN IF NOT EXISTS sale_price NUMERIC(12,2) NOT NULL DEFAULT 0""")
        c.execute("""ALTER TABLE pharmacy_stock_movements
                     ADD COLUMN IF NOT EXISTS supplier TEXT NOT NULL DEFAULT ''""")
        c.execute("""ALTER TABLE pharmacy_stock_movements
                     ADD COLUMN IF NOT EXISTS supplier_invoice_ref TEXT NOT NULL DEFAULT ''""")
        c.execute("""ALTER TABLE pharmacy_stock_movements
                     ADD COLUMN IF NOT EXISTS purchase_total NUMERIC(12,2) NOT NULL DEFAULT 0""")
    _seed_medicine_catalog(c)
    conn.commit()
    conn.close()


def search_patients(query: str) -> List[Dict]:
    needle = query.strip().lstrip("#").strip()
    conn = get_conn()
    c = conn.cursor()
    _execute(
        c,
        """SELECT id, child_name, child_age_years, phone
           FROM patients
           WHERE LOWER(child_name) LIKE %s OR phone LIKE %s OR CAST(id AS TEXT)=%s
           ORDER BY child_name
           LIMIT 30""",
        (f"%{needle.lower()}%", f"%{needle}%", needle),
    )
    rows = c.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def list_stock(query: str = "") -> List[Dict]:
    conn = get_conn()
    c = conn.cursor()
    needle = query.strip().lower()
    if needle:
        _execute(
            c,
            """SELECT * FROM pharmacy_stock
               WHERE LOWER(medicine_name) LIKE %s OR LOWER(manufacturer) LIKE %s
                  OR LOWER(batch_number) LIKE %s
               ORDER BY LOWER(medicine_name), expiry_date""",
            (f"%{needle}%", f"%{needle}%", f"%{needle}%"),
        )
    else:
        _execute(c, "SELECT * FROM pharmacy_stock ORDER BY LOWER(medicine_name), expiry_date")
    rows = c.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def list_medicine_catalog(query: str = "", limit: int = 1000) -> List[Dict]:
    conn = get_conn()
    c = conn.cursor()
    needle = query.strip().lower()
    if needle:
        pattern = f"%{needle}%"
        _execute(
            c,
            """SELECT * FROM pharmacy_medicine_catalog
               WHERE LOWER(medicine_name) LIKE %s
                  OR LOWER(generic_name) LIKE %s
                  OR LOWER(manufacturer) LIKE %s
                  OR LOWER(strength) LIKE %s
                  OR LOWER(dosage_form) LIKE %s
                  OR LOWER(category) LIKE %s
               ORDER BY LOWER(medicine_name), LOWER(strength), LOWER(dosage_form)
               LIMIT %s""",
            (pattern, pattern, pattern, pattern, pattern, pattern, limit),
        )
    else:
        _execute(
            c,
            """SELECT * FROM pharmacy_medicine_catalog
               ORDER BY LOWER(medicine_name), LOWER(strength), LOWER(dosage_form)
               LIMIT %s""",
            (limit,),
        )
    rows = c.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def receive_stock(
    medicine_name: str,
    manufacturer: str,
    strength: str,
    dosage_form: str,
    batch_number: str,
    expiry_date: str,
    quantity: int,
    reorder_level: int,
    sale_price: Decimal = Decimal("0.00"),
    purchase_unit_cost: Decimal = Decimal("0.00"),
    supplier: str = "",
    supplier_invoice_ref: str = "",
) -> Dict:
    conn = get_conn()
    c = conn.cursor()
    try:
        if not is_postgres():
            c.execute("BEGIN IMMEDIATE")
        else:
            c.execute("LOCK TABLE pharmacy_stock IN SHARE ROW EXCLUSIVE MODE")
        _execute(
            c,
            """SELECT id, expiry_date FROM pharmacy_stock
               WHERE LOWER(medicine_name)=LOWER(%s) AND LOWER(batch_number)=LOWER(%s)""",
            (medicine_name, batch_number),
        )
        existing = c.fetchone()
        if existing:
            if existing["expiry_date"] != expiry_date:
                raise ValueError("This medicine and batch already exist with a different expiry date.")
            stock_id = existing["id"]
            _execute(
                c,
                """UPDATE pharmacy_stock
                   SET quantity=quantity+%s, manufacturer=%s, strength=%s,
                           sale_price=%s,
                           dosage_form=%s, reorder_level=%s, updated_at=CURRENT_TIMESTAMP
                       WHERE id=%s""",
                    (quantity, manufacturer, strength, sale_price, dosage_form, reorder_level, stock_id),
            )
        else:
            stock_id = _insert_id(
                c,
                """INSERT INTO pharmacy_stock
                   (medicine_name, manufacturer, strength, dosage_form, batch_number,
                    expiry_date, quantity, sale_price, reorder_level)
                   VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (medicine_name, manufacturer, strength, dosage_form, batch_number,
                 expiry_date, quantity, sale_price, reorder_level),
            )
        purchase_total = (
            Decimal(str(purchase_unit_cost)) * quantity
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        _insert_id(
            c,
            """INSERT INTO pharmacy_stock_movements
               (stock_id, movement_type, quantity_delta, reason, supplier,
                supplier_invoice_ref, purchase_total)
               VALUES(%s,'received',%s,'Stock received',%s,%s,%s)""",
            (stock_id, quantity, supplier.strip(), supplier_invoice_ref.strip(), purchase_total),
        )
        conn.commit()
        return {
            "stock_id": stock_id,
            "quantity_added": quantity,
            "purchase_total": purchase_total,
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def adjust_stock(stock_id: int, quantity_delta: int, reason: str) -> Dict:
    conn = get_conn()
    c = conn.cursor()
    try:
        if not is_postgres():
            c.execute("BEGIN IMMEDIATE")
        _execute(c, "SELECT quantity FROM pharmacy_stock WHERE id=%s", (stock_id,))
        stock = c.fetchone()
        if not stock:
            raise KeyError("Medicine stock batch not found.")
        adjusted_quantity = stock["quantity"] + quantity_delta
        if adjusted_quantity < 0:
            raise ValueError("Stock adjustment cannot make the quantity negative.")
        _execute(
            c,
            """UPDATE pharmacy_stock
               SET quantity=%s, updated_at=CURRENT_TIMESTAMP WHERE id=%s""",
            (adjusted_quantity, stock_id),
        )
        _insert_id(
            c,
            """INSERT INTO pharmacy_stock_movements
               (stock_id, movement_type, quantity_delta, reason)
               VALUES(%s,'adjustment',%s,%s)""",
            (stock_id, quantity_delta, reason),
        )
        conn.commit()
        return {"stock_id": stock_id, "quantity": adjusted_quantity}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def dispense_stock(
    patient_id: int,
    stock_id: int,
    quantity: int,
    prescription_reference: str = "",
) -> Dict:
    conn = get_conn()
    c = conn.cursor()
    try:
        if not is_postgres():
            c.execute("BEGIN IMMEDIATE")
        _execute(
            c,
            f"""SELECT quantity, expiry_date, medicine_name
                FROM pharmacy_stock WHERE id=%s{" FOR UPDATE" if is_postgres() else ""}""",
            (stock_id,),
        )
        stock = c.fetchone()
        if not stock:
            raise KeyError("Medicine stock batch not found.")
        if stock["expiry_date"] < date.today().isoformat():
            raise ValueError("Expired medicine cannot be dispensed.")
        if stock["quantity"] < quantity:
            raise ValueError("Not enough stock for this quantity.")
        _execute(c, "SELECT id FROM patients WHERE id=%s", (patient_id,))
        if not c.fetchone():
            raise KeyError("Patient not found.")
        _execute(
            c,
            """UPDATE pharmacy_stock
               SET quantity=quantity-%s, updated_at=CURRENT_TIMESTAMP
               WHERE id=%s AND quantity >= %s""",
            (quantity, stock_id, quantity),
        )
        if c.rowcount != 1:
            raise ValueError("Stock changed before dispensing; refresh and try again.")
        movement_id = _insert_id(
            c,
            """INSERT INTO pharmacy_stock_movements
               (stock_id, patient_id, movement_type, quantity_delta, reason,
                prescription_reference)
               VALUES(%s,%s,'dispensed',%s,%s,%s)""",
            (stock_id, patient_id, -quantity, "Dispensed against paper prescription",
             prescription_reference.strip()),
        )
        conn.commit()
        return {
            "movement_id": movement_id,
            "medicine_name": stock["medicine_name"],
            "quantity_dispensed": quantity,
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def list_movements(patient_id: Optional[int] = None, limit: int = 100) -> List[Dict]:
    conn = get_conn()
    c = conn.cursor()
    if patient_id is None:
        _execute(
            c,
            """SELECT m.*, s.medicine_name, s.batch_number, p.child_name, p.id AS patient_number
               FROM pharmacy_stock_movements m
               JOIN pharmacy_stock s ON s.id=m.stock_id
               LEFT JOIN patients p ON p.id=m.patient_id
               ORDER BY m.created_at DESC LIMIT %s""",
            (limit,),
        )
    else:
        _execute(
            c,
            """SELECT m.*, s.medicine_name, s.batch_number, p.child_name, p.id AS patient_number
               FROM pharmacy_stock_movements m
               JOIN pharmacy_stock s ON s.id=m.stock_id
               LEFT JOIN patients p ON p.id=m.patient_id
               WHERE m.patient_id=%s
               ORDER BY m.created_at DESC LIMIT %s""",
            (patient_id, limit),
        )
    rows = c.fetchall()
    conn.close()
    return [dict(row) for row in rows]


def get_stock_alerts() -> List[Dict]:
    today = date.today()
    expiring_before = (today + timedelta(days=30)).isoformat()
    stock_rows = list_stock()
    groups: Dict[tuple, Dict] = {}
    result = []
    for row in stock_rows:
        key = (
            row["medicine_name"].strip().lower(),
            (row["strength"] or "").strip().lower(),
            (row["dosage_form"] or "").strip().lower(),
        )
        group = groups.setdefault(key, {
            **row,
            "quantity": 0,
            "reorder_level": 0,
            "batch_number": "All batches",
            "_key": key,
        })
        if row["expiry_date"] >= today.isoformat():
            group["quantity"] += row["quantity"]
            group["reorder_level"] = max(group["reorder_level"], row["reorder_level"])
        if row["expiry_date"] < today.isoformat():
            result.append({**row, "alert_type": "expired"})
        elif row["expiry_date"] <= expiring_before:
            result.append({**row, "alert_type": "expiring_soon"})

    for group in groups.values():
        if group["quantity"] <= group["reorder_level"]:
            group.pop("_key")
            group["alert_type"] = "low_stock"
            result.append(group)
    return result


def create_invoice(
    patient_id: int,
    items: List[Dict],
    discount: Decimal,
    payment_method: str,
    prescription_reference: str = "",
) -> Dict:
    quantities_by_stock: Dict[int, int] = {}
    for item in items:
        stock_id = int(item["stock_id"])
        quantities_by_stock[stock_id] = quantities_by_stock.get(stock_id, 0) + int(item["quantity"])
    if not quantities_by_stock:
        raise ValueError("Add at least one medicine to the bill.")

    conn = get_conn()
    c = conn.cursor()
    try:
        if not is_postgres():
            c.execute("BEGIN IMMEDIATE")
        _execute(c, "SELECT id, child_name, phone FROM patients WHERE id=%s", (patient_id,))
        patient = c.fetchone()
        if not patient:
            raise KeyError("Patient not found.")

        locked_stock = {}
        for stock_id, quantity in quantities_by_stock.items():
            lock_clause = " FOR UPDATE" if is_postgres() else ""
            _execute(
                c,
                f"""SELECT id, medicine_name, batch_number, expiry_date, quantity, sale_price
                    FROM pharmacy_stock WHERE id=%s{lock_clause}""",
                (stock_id,),
            )
            stock = c.fetchone()
            if not stock:
                raise KeyError(f"Medicine stock batch {stock_id} was not found.")
            if stock["expiry_date"] < date.today().isoformat():
                raise ValueError(f"{stock['medicine_name']} batch {stock['batch_number']} is expired.")
            if stock["quantity"] < quantity:
                raise ValueError(
                    f"Only {stock['quantity']} units of {stock['medicine_name']} are in stock."
                )
            unit_price = Decimal(str(stock["sale_price"])).quantize(Decimal("0.01"))
            if unit_price <= 0:
                raise ValueError(
                    f"Set a selling price for {stock['medicine_name']} before billing it."
                )
            locked_stock[stock_id] = (stock, quantity, unit_price)

        line_totals = {
            stock_id: (unit_price * quantity).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            for stock_id, (stock, quantity, unit_price) in locked_stock.items()
        }
        subtotal = sum(line_totals.values(), Decimal("0.00")).quantize(Decimal("0.01"))
        discount = Decimal(str(discount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if discount < 0 or discount > subtotal:
            raise ValueError("Discount must be between zero and the bill subtotal.")
        total = (subtotal - discount).quantize(Decimal("0.01"))
        invoice_id = _insert_id(
            c,
            """INSERT INTO pharmacy_invoices
               (patient_id, prescription_reference, subtotal, discount, total,
                payment_method, invoice_date)
               VALUES(%s,%s,%s,%s,%s,%s,%s)""",
            (patient_id, prescription_reference.strip(), subtotal, discount, total,
             payment_method, date.today().isoformat()),
        )
        invoice_number = f"PH-{date.today():%Y%m%d}-{invoice_id:06d}"
        _execute(
            c,
            "UPDATE pharmacy_invoices SET invoice_number=%s WHERE id=%s",
            (invoice_number, invoice_id),
        )

        item_details = []
        for stock_id, (stock, quantity, unit_price) in locked_stock.items():
            line_total = line_totals[stock_id]
            instruction = next(
                (str(item.get("instructions", "")).strip()
                 for item in items if int(item["stock_id"]) == stock_id),
                "",
            )
            _execute(
                c,
                """UPDATE pharmacy_stock SET quantity=quantity-%s,
                   updated_at=CURRENT_TIMESTAMP WHERE id=%s AND quantity >= %s""",
                (quantity, stock_id, quantity),
            )
            if c.rowcount != 1:
                raise ValueError(
                    f"Stock changed while billing {stock['medicine_name']}; refresh and try again."
                )
            _insert_id(
                c,
                """INSERT INTO pharmacy_invoice_items
                   (invoice_id, stock_id, medicine_name, batch_number, quantity,
                    unit_price, instructions, line_total)
                   VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""",
                (invoice_id, stock_id, stock["medicine_name"], stock["batch_number"],
                 quantity, unit_price, instruction, line_total),
            )
            _insert_id(
                c,
                """INSERT INTO pharmacy_stock_movements
                   (stock_id, patient_id, movement_type, quantity_delta, reason,
                    prescription_reference)
                   VALUES(%s,%s,'dispensed',%s,'Dispensed and billed',%s)""",
                (stock_id, patient_id, -quantity, invoice_number),
            )
            item_details.append({
                "medicine_name": stock["medicine_name"],
                "batch_number": stock["batch_number"],
                "quantity": quantity,
                "unit_price": unit_price,
                "instructions": instruction,
                "line_total": line_total,
            })

        conn.commit()
        return {
            "id": invoice_id,
            "invoice_number": invoice_number,
            "patient_id": patient_id,
            "patient_name": patient["child_name"],
            "patient_phone": patient["phone"],
            "prescription_reference": prescription_reference.strip(),
            "items": item_details,
            "subtotal": subtotal,
            "discount": discount,
            "total": total,
            "payment_method": payment_method,
            "invoice_date": date.today().isoformat(),
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_invoice(invoice_id: int) -> Optional[Dict]:
    conn = get_conn()
    c = conn.cursor()
    _execute(
        c,
        """SELECT i.*, p.child_name AS patient_name, p.phone AS patient_phone
           FROM pharmacy_invoices i
           JOIN patients p ON p.id=i.patient_id
           WHERE i.id=%s""",
        (invoice_id,),
    )
    invoice = c.fetchone()
    if not invoice:
        conn.close()
        return None
    _execute(
        c,
        """SELECT medicine_name, batch_number, quantity, unit_price,
                  instructions, line_total
           FROM pharmacy_invoice_items WHERE invoice_id=%s ORDER BY id""",
        (invoice_id,),
    )
    invoice_dict = dict(invoice)
    invoice_dict["items"] = [dict(row) for row in c.fetchall()]
    conn.close()
    return invoice_dict


def list_invoices(limit: int = 50) -> List[Dict]:
    conn = get_conn()
    c = conn.cursor()
    _execute(
        c,
        """SELECT i.id, i.invoice_number, i.patient_id, i.subtotal, i.discount,
                  i.total, i.payment_method, i.invoice_date, i.created_at,
                  p.child_name AS patient_name
           FROM pharmacy_invoices i
           JOIN patients p ON p.id=i.patient_id
           ORDER BY i.id DESC LIMIT %s""",
        (limit,),
    )
    rows = c.fetchall()
    conn.close()
    return [dict(row) for row in rows]
