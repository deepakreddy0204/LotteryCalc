"""Calculation & reconciliation engine.

Business logic (spec section 4):
- Ticket Value = Ticket Count x Denomination
- Three strictly separated values:
    1. Total ticket inventory value
    2. Activated ticket inventory value
    3. Calculated shift sales = Beginning inventory value - Ending inventory value
- Shift-to-shift reconciliation and discrepancy detection.
"""
from decimal import Decimal
from typing import List, Dict, Optional
from sqlalchemy.orm import Session

from .models import Scan, ShiftSession, Discrepancy

ZERO = Decimal("0.00")


def compute_totals(db: Session, shift_session_id: int, inventory_type: str) -> Dict:
    """Count/value totals for one inventory list (OPENING or CLOSING)."""
    scans = (
        db.query(Scan)
        .filter(Scan.shift_session_id == shift_session_id,
                Scan.inventory_type == inventory_type,
                Scan.voided == False)  # noqa: E712
        .all()
    )
    count = len(scans)
    value = sum((Decimal(str(s.denomination)) for s in scans), ZERO)
    act = [s for s in scans if s.activated]
    act_count = len(act)
    act_value = sum((Decimal(str(s.denomination)) for s in act), ZERO)
    return {
        "count": count,
        "value": value.quantize(Decimal("0.01")),
        "activated_count": act_count,
        "activated_value": act_value.quantize(Decimal("0.01")),
        "nonactivated_count": count - act_count,
        "nonactivated_value": (value - act_value).quantize(Decimal("0.01")),
    }


def ticket_key(scan: Scan) -> tuple:
    """Identity of a physical ticket: UPC + printed number + physical seq."""
    return (scan.upc, scan.ticket_number, scan.seq)


def detect_shift_discrepancies(db: Session, session: ShiftSession,
                               persist: bool = True) -> List[Dict]:
    """Compare OPENING vs CLOSING inventories of the same shift session.

    Flags:
      - Tickets present at opening but missing at closing (sold or lost).
      - Unexpected additional tickets at closing.
      - Activation status changed during the shift.
    Missing tickets are treated as SOLD when their activation status was
    unchanged-but-absent? No: per spec we do NOT assume activation alone is a
    sale; missing tickets are simply flagged for investigation. Sales come from
    Beginning Value - Ending Value.
    """
    opening = (db.query(Scan)
               .filter(Scan.shift_session_id == session.id,
                       Scan.inventory_type == "OPENING",
                       Scan.voided == False).all())  # noqa: E712
    closing = (db.query(Scan)
               .filter(Scan.shift_session_id == session.id,
                       Scan.inventory_type == "CLOSING",
                       Scan.voided == False).all())  # noqa: E712

    open_map = {ticket_key(s): s for s in opening}
    close_map = {ticket_key(s): s for s in closing}

    issues: List[Dict] = []

    for key, s in open_map.items():
        if key not in close_map:
            issues.append({
                "kind": "MISSING_AT_CLOSING",
                "upc": s.upc,
                "ticket_number": s.ticket_number,
                "expected_value": Decimal(str(s.denomination)),
                "actual_value": ZERO,
                "message": (f"Ticket {s.ticket_number} ({s.game_name}, UPC {s.upc}) "
                            f"present at opening but missing at closing."),
            })
            s.flag = "MISSING_AT_CLOSING"
        else:
            c = close_map[key]
            if c.activated != s.activated:
                direction = "ACTIVATED" if c.activated else "DEACTIVATED"
                issues.append({
                    "kind": "ACTIVATION_CHANGED",
                    "upc": s.upc,
                    "ticket_number": s.ticket_number,
                    "expected_value": Decimal(str(s.denomination)),
                    "actual_value": Decimal(str(s.denomination)),
                    "message": (f"Ticket {s.ticket_number} was {direction} during "
                                f"the shift (opening={s.activated}, closing={c.activated})."),
                })
                c.flag = "ACTIVATION_CHANGED"

    for key, c in close_map.items():
        if key not in open_map:
            issues.append({
                "kind": "UNEXPECTED_TICKET",
                "upc": c.upc,
                "ticket_number": c.ticket_number,
                "expected_value": ZERO,
                "actual_value": Decimal(str(c.denomination)),
                "message": (f"Unexpected ticket {c.ticket_number} (UPC {c.upc}) found "
                            f"at closing but not in opening inventory."),
            })
            c.flag = "ADDED_AT_CLOSING"

    if persist and issues:
        for i in issues:
            db.add(Discrepancy(
                store_id=session.store_id,
                business_date=session.business_date,
                shift_session_id=session.id,
                kind=i["kind"],
                upc=i["upc"],
                ticket_number=i["ticket_number"],
                expected_value=i["expected_value"],
                actual_value=i["actual_value"],
                message=i["message"],
            ))
    return issues


def previous_closing(db: Session, session: ShiftSession) -> Optional[ShiftSession]:
    """Find the most recent CLOSED shift for this store before this one."""
    return (db.query(ShiftSession)
            .filter(ShiftSession.store_id == session.store_id,
                    ShiftSession.status == "CLOSED",
                    ShiftSession.id != session.id,
                    ((ShiftSession.business_date < session.business_date) |
                     ((ShiftSession.business_date == session.business_date) &
                      (ShiftSession.opened_at < session.opened_at))))
            .order_by(ShiftSession.business_date.desc(),
                      ShiftSession.opened_at.desc())
            .first())


def validate_next_shift_carry_forward(db: Session, session: ShiftSession,
                                      persist: bool = True) -> Dict:
    """The next shift's OPENING inventory must match the previous shift's CLOSING.

    Returns {"ok": bool, "issues": [...], "expected": {...}, "actual": {...}}.
    Does NOT silently carry forward incorrect balances — caller must alert.
    """
    prev = previous_closing(db, session)
    if not prev:
        return {"ok": True, "issues": [], "expected": None,
                "actual": None, "previous_shift": None}

    expected = {
        "count": prev.closing_count,
        "value": Decimal(str(prev.closing_value)),
        "activated_count": prev.closing_activated_count,
        "activated_value": Decimal(str(prev.closing_activated_value)),
    }
    actual = compute_totals(db, session.id, "OPENING")

    issues: List[Dict] = []

    # Ticket-level comparison: previous closing scans vs this opening scans
    prev_scans = (db.query(Scan)
                  .filter(Scan.shift_session_id == prev.id,
                          Scan.inventory_type == "CLOSING",
                          Scan.voided == False).all())  # noqa: E712
    cur_scans = (db.query(Scan)
                 .filter(Scan.shift_session_id == session.id,
                         Scan.inventory_type == "OPENING",
                         Scan.voided == False).all())  # noqa: E712
    prev_keys = {ticket_key(s): s for s in prev_scans}
    cur_keys = {ticket_key(s): s for s in cur_scans}

    for key, s in prev_keys.items():
        if key not in cur_keys:
            issues.append({
                "kind": "NEXT_SHIFT_MISMATCH",
                "upc": s.upc, "ticket_number": s.ticket_number,
                "expected_value": Decimal(str(s.denomination)), "actual_value": ZERO,
                "message": (f"Ticket {s.ticket_number} (UPC {s.upc}) was in the previous "
                            f"shift's closing inventory but is missing from this shift's "
                            f"opening inventory."),
            })
    for key, s in cur_keys.items():
        if key not in prev_keys:
            issues.append({
                "kind": "NEXT_SHIFT_MISMATCH",
                "upc": s.upc, "ticket_number": s.ticket_number,
                "expected_value": ZERO, "actual_value": Decimal(str(s.denomination)),
                "message": (f"Ticket {s.ticket_number} (UPC {s.upc}) appears in this "
                            f"shift's opening inventory but was not in the previous "
                            f"shift's closing inventory."),
            })

    if expected["count"] != actual["count"]:
        issues.append({
            "kind": "NEXT_SHIFT_MISMATCH",
            "upc": None, "ticket_number": None,
            "expected_value": expected["value"], "actual_value": actual["value"],
            "message": (f"Opening count {actual['count']} does not match previous "
                        f"closing count {expected['count']}."),
        })

    ok = len(issues) == 0
    if persist and issues:
        for i in issues:
            db.add(Discrepancy(
                store_id=session.store_id,
                business_date=session.business_date,
                shift_session_id=session.id,
                **i,
            ))
    return {"ok": ok, "issues": issues, "expected": expected,
            "actual": actual, "previous_shift": prev.id}


def calculate_sales(beginning_value: Decimal, ending_value: Decimal) -> Decimal:
    """Lottery Sales = Beginning Inventory Value - Ending Inventory Value."""
    return (Decimal(str(beginning_value)) - Decimal(str(ending_value))).quantize(Decimal("0.01"))


def duplicate_check(db: Session, shift_session_id: int, inventory_type: str,
                    upc: str, ticket_number: str) -> Optional[Scan]:
    """Return an existing non-voided scan with the exact same UPC + ticket
    number in the same inventory list (accidental duplicate candidate)."""
    return (db.query(Scan)
            .filter(Scan.shift_session_id == shift_session_id,
                    Scan.inventory_type == inventory_type,
                    Scan.upc == upc,
                    Scan.ticket_number == ticket_number,
                    Scan.voided == False)  # noqa: E712
            .order_by(Scan.seq.desc())
            .first())
