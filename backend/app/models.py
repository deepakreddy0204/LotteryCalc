"""SQLAlchemy ORM models for the Lottery Inventory & Sales Reconciliation app.

Key design decisions (per spec section 8 - Strict Development Rules):
- Opening and closing inventories are strictly separated: every scanned ticket
  is stored in `scans` with an explicit inventory_type ('OPENING' | 'CLOSING').
- Full audit trail: scans keep employee_id, timestamps, activation status at
  scan time, and shift linkage. Historical records are never overwritten;
  corrections create new rows / flags.
- Tickets sharing the same UPC are differentiated by printed ticket number +
  physical sequence index (each confirmed physical ticket counted separately).
"""
from datetime import datetime, date as date_type
from sqlalchemy import (
    Column, Integer, String, Numeric, Boolean, DateTime, Date, ForeignKey,
    Text, UniqueConstraint, Index,
)
from sqlalchemy.orm import relationship
from .database import Base


class Store(Base):
    __tablename__ = "stores"
    id = Column(Integer, primary_key=True)
    name = Column(String(200), nullable=False)
    address = Column(String(300))
    timezone = Column(String(60), default="America/New_York")
    created_at = Column(DateTime, default=datetime.utcnow)

    users = relationship("User", back_populates="store")
    shifts = relationship("ShiftConfig", back_populates="store")


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    store_id = Column(Integer, ForeignKey("stores.id"), nullable=False)
    username = Column(String(100), unique=True, nullable=False)
    full_name = Column(String(200), nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(20), default="employee")  # 'admin' | 'employee'
    active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    store = relationship("Store", back_populates="users")


class GameUpc(Base):
    """Registered lottery game UPCs -> game name + denomination."""
    __tablename__ = "game_upcs"
    id = Column(Integer, primary_key=True)
    upc = Column(String(40), unique=True, nullable=False, index=True)
    game_name = Column(String(200), nullable=False)
    denomination = Column(Numeric(10, 2), nullable=False)
    active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by = Column(Integer, ForeignKey("users.id"))


class ShiftConfig(Base):
    """Admin-configurable shift template (2..5 shifts/day, overnight support)."""
    __tablename__ = "shift_configs"
    __table_args__ = (
        UniqueConstraint("store_id", "name", name="uq_shift_store_name"),
    )
    id = Column(Integer, primary_key=True)
    store_id = Column(Integer, ForeignKey("stores.id"), nullable=False)
    name = Column(String(100), nullable=False)          # Morning/Afternoon/Night
    start_time = Column(String(5), nullable=False)      # "06:00"
    end_time = Column(String(5), nullable=False)        # "14:00"
    overnight = Column(Boolean, default=False)          # end < start => next day
    order_index = Column(Integer, default=0)            # ordering within business day
    enabled = Column(Boolean, default=True)

    store = relationship("Store", back_populates="shifts")


class ShiftAssignment(Base):
    """Employee assigned to a shift config (optional scheduling)."""
    __tablename__ = "shift_assignments"
    id = Column(Integer, primary_key=True)
    shift_config_id = Column(Integer, ForeignKey("shift_configs.id"))
    user_id = Column(Integer, ForeignKey("users.id"))
    weekday = Column(Integer)  # 0=Mon..6=Sun, NULL = any day


class ShiftSession(Base):
    """A concrete shift instance for a business date, opened by an employee."""
    __tablename__ = "shift_sessions"
    __table_args__ = (
        Index("ix_shift_session_date", "business_date", "store_id"),
    )
    id = Column(Integer, primary_key=True)
    store_id = Column(Integer, ForeignKey("stores.id"), nullable=False)
    shift_config_id = Column(Integer, ForeignKey("shift_configs.id"), nullable=True)
    business_date = Column(Date, nullable=False)
    shift_name = Column(String(100), nullable=False)
    status = Column(String(20), default="OPEN")  # OPEN | CLOSED
    opened_by = Column(Integer, ForeignKey("users.id"))
    closed_by = Column(Integer, ForeignKey("users.id"))
    opened_at = Column(DateTime, default=datetime.utcnow)
    closed_at = Column(DateTime)

    # Snapshot totals computed on Finish Opening / Finish Closing
    opening_count = Column(Integer, default=0)
    opening_value = Column(Numeric(12, 2), default=0)
    opening_activated_count = Column(Integer, default=0)
    opening_activated_value = Column(Numeric(12, 2), default=0)
    closing_count = Column(Integer, default=0)
    closing_value = Column(Numeric(12, 2), default=0)
    closing_activated_count = Column(Integer, default=0)
    closing_activated_value = Column(Numeric(12, 2), default=0)
    calculated_sales = Column(Numeric(12, 2), default=0)
    reconciliation_status = Column(String(20), default="PENDING")  # MATCHED/DISCREPANCY/PENDING
    notes = Column(Text)


class Scan(Base):
    """One row per CONFIRMED physical ticket scan (never saved before all three
    confirmations: UPC recognized, ticket number confirmed, activation answered).
    """
    __tablename__ = "scans"
    __table_args__ = (
        Index("ix_scan_shift_inv", "shift_session_id", "inventory_type"),
        Index("ix_scan_ticket", "ticket_number"),
    )
    id = Column(Integer, primary_key=True)
    store_id = Column(Integer, ForeignKey("stores.id"), nullable=False)
    shift_session_id = Column(Integer, ForeignKey("shift_sessions.id"), nullable=False)
    inventory_type = Column(String(10), nullable=False)  # OPENING | CLOSING
    upc = Column(String(40), nullable=False)
    game_name = Column(String(200), nullable=False)
    denomination = Column(Numeric(10, 2), nullable=False)
    ticket_number = Column(String(60), nullable=False)   # OCR-confirmed printed number
    ticket_number_source = Column(String(10), default="OCR")  # OCR | MANUAL_EDIT
    ocr_confidence = Column(Numeric(5, 4))
    activated = Column(Boolean, nullable=False)
    seq = Column(Integer, default=1)  # physical sequence for same upc+ticket dup handling
    employee_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    scanned_at = Column(DateTime, default=datetime.utcnow)
    duplicate_ack = Column(Boolean, default=False)  # employee confirmed a repeat scan
    flag = Column(String(40))  # MISSING_AT_CLOSING / ADDED_AT_CLOSING / ACTIVATION_CHANGED etc.
    voided = Column(Boolean, default=False)         # corrections never delete history
    void_reason = Column(String(300))


class ScanEvent(Base):
    """Immutable audit log of everything that happens during scanning."""
    __tablename__ = "scan_events"
    id = Column(Integer, primary_key=True)
    scan_id = Column(Integer, ForeignKey("scans.id"), nullable=True)
    shift_session_id = Column(Integer, ForeignKey("shift_sessions.id"))
    user_id = Column(Integer, ForeignKey("users.id"))
    event = Column(String(60), nullable=False)
    detail = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)


class Discrepancy(Base):
    """Detected reconciliation issues, persisted for investigation."""
    __tablename__ = "discrepancies"
    id = Column(Integer, primary_key=True)
    store_id = Column(Integer, ForeignKey("stores.id"), nullable=False)
    business_date = Column(Date, nullable=False)
    shift_session_id = Column(Integer, ForeignKey("shift_sessions.id"))
    kind = Column(String(40), nullable=False)
    # MISSING_AT_CLOSING | UNEXPECTED_TICKET | ACTIVATION_CHANGED |
    # NEXT_SHIFT_MISMATCH | VALUE_MISMATCH
    upc = Column(String(40))
    ticket_number = Column(String(60))
    expected_value = Column(Numeric(12, 2), default=0)
    actual_value = Column(Numeric(12, 2), default=0)
    message = Column(Text)
    resolved = Column(Boolean, default=False)
    resolved_by = Column(Integer, ForeignKey("users.id"))
    resolved_at = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)
