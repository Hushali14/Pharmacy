from __future__ import annotations

from datetime import date
from decimal import Decimal
import hmac
from typing import Literal, Optional

from fastapi import APIRouter, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator

from models.auth_security import has_validated_staff_role, new_auth_session, verify_password
from models.database import get_staff_account
from models import pharmacy
from config import staff_env_credentials
from staff_portal import (check_login_throttle, clear_login_failures,
                          record_login_failure, require_portal_key)

router = APIRouter(prefix="/pharmacy", tags=["Pharmacy"])


def _check_credentials(username: Optional[str], password: Optional[str]) -> None:
    if has_validated_staff_role("pharmacy"):
        return
    account = get_staff_account("pharmacy")
    env_username, env_password = staff_env_credentials("pharmacy")
    account_ready = bool(account and account.get("setup_done"))
    env_ready = bool(env_username and env_password)
    if not account_ready and not env_ready:
        raise HTTPException(
            503,
            "Pharmacy account is not set up yet. Complete first-time setup.",
        )

    account_matches = bool(
        account_ready
        and username
        and hmac.compare_digest(
            username.strip().casefold().encode("utf-8"),
            account["username"].strip().casefold().encode("utf-8"),
        )
        and verify_password(password or "", account["password_hash"])
    )
    env_matches = bool(
        env_ready
        and username
        and password
        and hmac.compare_digest(
            username.strip().casefold().encode("utf-8"),
            env_username.strip().casefold().encode("utf-8"),
        )
        and hmac.compare_digest(password.encode("utf-8"), env_password.encode("utf-8"))
    )
    if not (account_matches or env_matches):
        raise HTTPException(401, "Incorrect pharmacy username or password.")


class PharmacyLogin(BaseModel):
    username: str
    password: str


@router.post("/login")
async def login(data: PharmacyLogin, request: Request):
    require_portal_key(request)
    check_login_throttle(request, "pharmacy")
    try:
        _check_credentials(data.username, data.password)
    except HTTPException as exc:
        if exc.status_code == 401:
            record_login_failure(request, "pharmacy")
        raise
    clear_login_failures(request, "pharmacy")
    session = new_auth_session("pharmacy", "pharmacy")
    account = get_staff_account("pharmacy")
    session_username = (
        account["username"] if account and account.get("setup_done")
        else data.username.strip()
    )
    return {
        "ok": True, "role": "pharmacy", "username": session_username,
        "token": session["token"], "expires_at": session["expires_at"],
    }


class ReceiveStock(BaseModel):
    medicine_name: str = Field(min_length=1, max_length=160)
    manufacturer: str = Field(default="", max_length=120)
    strength: str = Field(default="", max_length=120)
    dosage_form: str = Field(default="", max_length=80)
    batch_number: str = Field(min_length=1, max_length=80)
    expiry_date: str
    quantity: int = Field(gt=0, le=100000)
    reorder_level: int = Field(default=5, ge=0, le=100000)
    sale_price: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=10, decimal_places=2)
    purchase_unit_cost: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=10, decimal_places=2)
    supplier: str = Field(default="", max_length=160)
    supplier_invoice_ref: str = Field(default="", max_length=120)

    @field_validator("medicine_name", "batch_number")
    @classmethod
    def required_values_are_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank.")
        return value

    @field_validator("expiry_date")
    @classmethod
    def validate_expiry_date(cls, value: str) -> str:
        try:
            expiry = date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("Expiry date must use YYYY-MM-DD format.") from exc
        if expiry < date.today():
            raise ValueError("Expired stock cannot be received.")
        return value


class AdjustStock(BaseModel):
    quantity_delta: int = Field(ge=-100000, le=100000)
    reason: str = Field(min_length=3, max_length=240)

    @field_validator("quantity_delta")
    @classmethod
    def adjustment_must_change_stock(cls, value: int) -> int:
        if value == 0:
            raise ValueError("Quantity adjustment cannot be zero.")
        return value


class DispenseStock(BaseModel):
    patient_id: int = Field(gt=0)
    stock_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=100000)
    prescription_reference: str = Field(default="", max_length=240)


class InvoiceItem(BaseModel):
    stock_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=100000)
    instructions: str = Field(default="", max_length=240)


class CreateInvoice(BaseModel):
    patient_id: int = Field(gt=0)
    prescription_reference: str = Field(default="", max_length=240)
    payment_method: Literal["Cash", "UPI", "Card", "Other"]
    discount: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=10, decimal_places=2)
    items: list[InvoiceItem] = Field(min_length=1, max_length=50)


@router.get("/patients")
async def find_patients(
    q: str = Query(min_length=1, max_length=120),
    x_pharmacy_username: Optional[str] = Header(None),
    x_pharmacy_password: Optional[str] = Header(None),
):
    _check_credentials(x_pharmacy_username, x_pharmacy_password)
    patients = pharmacy.search_patients(q)
    return {"patients": patients}


@router.get("/stock")
async def get_stock(
    q: str = Query(default="", max_length=160),
    x_pharmacy_username: Optional[str] = Header(None),
    x_pharmacy_password: Optional[str] = Header(None),
):
    _check_credentials(x_pharmacy_username, x_pharmacy_password)
    rows = pharmacy.list_stock(q)
    all_rows = rows if not q else pharmacy.list_stock()
    return {
        "stock": rows,
        "low_stock_count": sum(
            1 for row in all_rows if row["quantity"] <= row["reorder_level"]
        ),
    }


@router.get("/catalog")
async def get_medicine_catalog(
    q: str = Query(default="", max_length=160),
    x_pharmacy_username: Optional[str] = Header(None),
    x_pharmacy_password: Optional[str] = Header(None),
):
    _check_credentials(x_pharmacy_username, x_pharmacy_password)
    return {"catalog": pharmacy.list_medicine_catalog(q)}


@router.post("/stock")
async def receive_stock(
    data: ReceiveStock,
    x_pharmacy_username: Optional[str] = Header(None),
    x_pharmacy_password: Optional[str] = Header(None),
):
    _check_credentials(x_pharmacy_username, x_pharmacy_password)
    try:
        return pharmacy.receive_stock(
            data.medicine_name.strip(),
            data.manufacturer.strip(),
            data.strength.strip(),
            data.dosage_form.strip(),
            data.batch_number.strip(),
            data.expiry_date,
            data.quantity,
            data.reorder_level,
            data.sale_price,
            data.purchase_unit_cost,
            data.supplier,
            data.supplier_invoice_ref,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/stock/{stock_id}/adjust")
async def adjust_stock(
    stock_id: int,
    data: AdjustStock,
    x_pharmacy_username: Optional[str] = Header(None),
    x_pharmacy_password: Optional[str] = Header(None),
):
    _check_credentials(x_pharmacy_username, x_pharmacy_password)
    try:
        return pharmacy.adjust_stock(stock_id, data.quantity_delta, data.reason.strip())
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/dispense")
async def dispense(
    data: DispenseStock,
    x_pharmacy_username: Optional[str] = Header(None),
    x_pharmacy_password: Optional[str] = Header(None),
):
    _check_credentials(x_pharmacy_username, x_pharmacy_password)
    try:
        return pharmacy.dispense_stock(
            data.patient_id,
            data.stock_id,
            data.quantity,
            data.prescription_reference,
        )
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/movements")
async def get_movements(
    patient_id: Optional[int] = Query(default=None, gt=0),
    x_pharmacy_username: Optional[str] = Header(None),
    x_pharmacy_password: Optional[str] = Header(None),
):
    _check_credentials(x_pharmacy_username, x_pharmacy_password)
    return {"movements": pharmacy.list_movements(patient_id)}


@router.get("/alerts")
async def get_stock_alerts(
    x_pharmacy_username: Optional[str] = Header(None),
    x_pharmacy_password: Optional[str] = Header(None),
):
    _check_credentials(x_pharmacy_username, x_pharmacy_password)
    alerts = pharmacy.get_stock_alerts()
    return {
        "alerts": alerts,
        "low_stock_count": sum(1 for item in alerts if item["alert_type"] == "low_stock"),
        "expiry_count": sum(1 for item in alerts if item["alert_type"] in {"expired", "expiring_soon"}),
    }


@router.post("/invoices")
async def create_invoice(
    data: CreateInvoice,
    x_pharmacy_username: Optional[str] = Header(None),
    x_pharmacy_password: Optional[str] = Header(None),
):
    _check_credentials(x_pharmacy_username, x_pharmacy_password)
    try:
        return pharmacy.create_invoice(
            patient_id=data.patient_id,
            items=[item.model_dump() for item in data.items],
            discount=data.discount,
            payment_method=data.payment_method,
            prescription_reference=data.prescription_reference,
        )
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/invoices")
async def list_invoices(
    x_pharmacy_username: Optional[str] = Header(None),
    x_pharmacy_password: Optional[str] = Header(None),
):
    _check_credentials(x_pharmacy_username, x_pharmacy_password)
    return {"invoices": pharmacy.list_invoices()}


@router.get("/invoices/{invoice_id}")
async def get_invoice(
    invoice_id: int,
    x_pharmacy_username: Optional[str] = Header(None),
    x_pharmacy_password: Optional[str] = Header(None),
):
    _check_credentials(x_pharmacy_username, x_pharmacy_password)
    invoice = pharmacy.get_invoice(invoice_id)
    if not invoice:
        raise HTTPException(404, "Invoice not found.")
    return invoice
