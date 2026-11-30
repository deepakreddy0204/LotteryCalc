"""Pydantic schemas (request/response models)."""
from datetime import date, datetime
from decimal import Decimal
from typing import Optional, List
from pydantic import BaseModel, ConfigDict


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Auth ----------
class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "UserOut"


class UserOut(ORMModel):
    id: int
    store_id: int
    username: str
    full_name: str
    role: str


class UserCreate(BaseModel):
    username: str
    full_name: str
    password: str
    role: str = "employee"
    store_id: Optional[int] = None


# ---------- UPC registry ----------
class GameUpcOut(ORMModel):
    id: int
    upc: str
    game_name: str
    denomination: Decimal
    active: bool


class GameUpcCreate(BaseModel):
    upc: str
    game_name: str
    denomination: Decimal
    active: bool = True


class UpcLookupOut(BaseModel):
    found: bool
    upc: str
    game_name: Optional[str] = None
    denomination: Optional[Decimal] = None


# ---------- Shift config ----------
class ShiftConfigOut(ORMModel):
    id: int
    store_id: int
    name: str
    start_time: str
    end_time: str
    overnight: bool
    order_index: int
    enabled: bool


class ShiftConfigIn(BaseModel):
    name: str
    start_time: str
    end_time: str
    overnight: bool = False
    order_index: int = 0
    enabled: bool = True


# ---------- OCR ----------
class OcrRequest(BaseModel):
    image_base64: str
    min_length: int = 4


class OcrResponse(BaseModel):
    ticket_number: Optional[str] = None
    confidence: float = 0.0
    raw_lines: List[str] = []


# ---------- Scanning workflow ----------
class ScanConfirm(BaseModel):
    shift_session_id: int
    inventory_type: str          # OPENING | CLOSING
    upc: str
    ticket_number: str
    ticket_number_source: str = "OCR"   # OCR | MANUAL_EDIT
    ocr_confidence: Optional[float] = None
    activated: bool
    confirm_duplicate: bool = False     # employee acknowledged a duplicate scan


class ScanOut(ORMModel):
    id: int
    shift_session_id: int
    inventory_type: str
    upc: str
    game_name: str
    denomination: Decimal
    ticket_number: str
    activated: bool
    seq: int
    employee_id: int
    scanned_at: datetime
    duplicate_ack: bool
    flag: Optional[str] = None


class ScanResult(BaseModel):
    saved: bool
    scan: Optional[ScanOut] = None
    duplicate_detected: bool = False
    message: str = ""
    live_stats: dict = {}


class VoidRequest(BaseModel):
    reason: str


# ---------- Shift lifecycle ----------
class ShiftStart(BaseModel):
    business_date: Optional[date] = None
    shift_config_id: Optional[int] = None


class TotalsOut(BaseModel):
    count: int
    value: Decimal
    activated_count: int
    activated_value: Decimal
    nonactivated_count: int
    nonactivated_value: Decimal


class ShiftSessionOut(ORMModel):
    id: int
    store_id: int
    shift_config_id: Optional[int] = None
    business_date: date
    shift_name: str
    status: str
    opened_by: Optional[int] = None
    closed_by: Optional[int] = None
    opened_at: Optional[datetime] = None
    closed_at: Optional[datetime] = None
    opening_count: int
    opening_value: Decimal
    opening_activated_count: int
    opening_activated_value: Decimal
    closing_count: int
    closing_value: Decimal
    closing_activated_count: int
    closing_activated_value: Decimal
    calculated_sales: Decimal
    reconciliation_status: str


class FinishResponse(BaseModel):
    session: ShiftSessionOut
    totals: TotalsOut
    sales: Optional[Decimal] = None
    discrepancies: List[dict] = []
    carry_forward_ok: Optional[bool] = None


# ---------- Reconciliation ----------
class DiscrepancyOut(ORMModel):
    id: int
    business_date: date
    kind: str
    upc: Optional[str] = None
    ticket_number: Optional[str] = None
    expected_value: Decimal
    actual_value: Decimal
    message: Optional[str] = None
    resolved: bool


# ---------- Reports ----------
class ReportRequest(BaseModel):
    report_type: str            # detailed | summary | daily
    shift_session_id: Optional[int] = None
    business_date: Optional[date] = None
    fmt: str = "json"           # json | pdf | xlsx


TokenResponse.model_rebuild()
