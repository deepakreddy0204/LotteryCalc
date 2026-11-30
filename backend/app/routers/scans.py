"""Core scanning workflow endpoints.

Enforces the strict rules:
- No partial saves: /scan/confirm requires upc + ticket_number + activated.
- UPC must be registered (else 422 'UPC_NOT_REGISTERED' -> admin registration
  prompt on mobile).
- Duplicate handling: exact same ticket number + UPC in the same inventory list
  returns duplicate_detected=true unless confirm_duplicate=true; legitimate
  multiple physical tickets with the same UPC are allowed (differentiated by
  printed ticket number, and repeated confirmed scans get an incremented seq).
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User, Scan, GameUpc, ShiftSession, ScanEvent
from ..schemas import ScanConfirm, ScanResult, ScanOut, VoidRequest
from ..auth import get_current_user
from ..engine import compute_totals, duplicate_check

router = APIRouter(prefix="/api/scans", tags=["scanning"])


def _get_open_session(db: Session, shift_session_id: int, user: User) -> ShiftSession:
    session = db.query(ShiftSession).get(shift_session_id)
    if not session or session.store_id != user.store_id:
        raise HTTPException(status_code=404, detail="Shift session not found")
    return session


@router.get("/upc/lookup")
def lookup_upc(upc: str = Query(..., min_length=6),
               db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    """Step 1 of the scan workflow: resolve UPC -> game name + denomination."""
    rec = db.query(GameUpc).filter(GameUpc.upc == upc.strip(),
                                   GameUpc.active == True).first()  # noqa: E712
    if not rec:
        return {"found": False, "upc": upc, "error_code": "UPC_NOT_REGISTERED",
                "message": "This UPC is not registered. Administrator must register it."}
    return {"found": True, "upc": rec.upc, "game_name": rec.game_name,
            "denomination": rec.denomination}


@router.post("/upc/register", response_model=dict)
def register_upc(body: dict, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    """Admin registers a new UPC (game name + denomination)."""
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator privileges required")
    upc = str(body.get("upc", "")).strip()
    game_name = str(body.get("game_name", "")).strip()
    try:
        denomination = float(body.get("denomination"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Invalid denomination")
    if not upc or not game_name or denomination <= 0:
        raise HTTPException(status_code=422,
                            detail="upc, game_name and positive denomination are required")
    existing = db.query(GameUpc).filter(GameUpc.upc == upc).first()
    if existing:
        existing.game_name = game_name
        existing.denomination = denomination
        existing.active = True
        db.commit()
        db.refresh(existing)
        return {"id": existing.id, "upc": existing.upc,
                "game_name": existing.game_name,
                "denomination": float(existing.denomination), "updated": True}
    rec = GameUpc(upc=upc, game_name=game_name, denomination=denomination,
                  created_by=user.id)
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return {"id": rec.id, "upc": rec.upc, "game_name": rec.game_name,
            "denomination": float(rec.denomination), "updated": False}


@router.post("/confirm", response_model=ScanResult)
def confirm_scan(body: ScanConfirm, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    """Steps 2-4: save ONLY after UPC recognized + ticket number confirmed +
    activation explicitly answered. Server re-validates all three."""
    inventory_type = body.inventory_type.upper()
    if inventory_type not in ("OPENING", "CLOSING"):
        raise HTTPException(status_code=422,
                            detail="inventory_type must be OPENING or CLOSING")
    if not body.ticket_number or not body.ticket_number.strip():
        raise HTTPException(status_code=422,
                            detail="Ticket number must be confirmed before saving")

    session = _get_open_session(db, body.shift_session_id, user)

    game = db.query(GameUpc).filter(GameUpc.upc == body.upc.strip(),
                                    GameUpc.active == True).first()  # noqa: E712
    if not game:
        raise HTTPException(status_code=422, detail={
            "error_code": "UPC_NOT_REGISTERED",
            "message": f"UPC {body.upc} is not registered. Ask an administrator to register it.",
        })

    # --- Duplicate handling (Rule 4: no silent duplicates) ---
    dup = duplicate_check(db, session.id, inventory_type, game.upc,
                          body.ticket_number.strip())
    if dup and not body.confirm_duplicate:
        db.add(ScanEvent(shift_session_id=session.id, user_id=user.id,
                         event="DUPLICATE_REJECTED",
                         detail=f"UPC {game.upc} ticket {body.ticket_number}"))
        db.commit()
        return ScanResult(saved=False, duplicate_detected=True,
                          message=("Duplicate detected: this exact ticket number and UPC "
                                   "was already scanned in this inventory list. Confirm if "
                                   "this is a second physical ticket."),
                          live_stats=compute_totals(db, session.id, inventory_type))

    seq = (dup.seq + 1) if dup else 1
    scan = Scan(
        store_id=session.store_id,
        shift_session_id=session.id,
        inventory_type=inventory_type,
        upc=game.upc,
        game_name=game.game_name,
        denomination=game.denomination,
        ticket_number=body.ticket_number.strip(),
        ticket_number_source=body.ticket_number_source.upper(),
        ocr_confidence=body.ocr_confidence,
        activated=bool(body.activated),
        seq=seq,
        employee_id=user.id,
        scanned_at=datetime.utcnow(),
        duplicate_ack=bool(dup),
    )
    db.add(scan)
    db.add(ScanEvent(shift_session_id=session.id, user_id=user.id,
                     event="SCAN_CONFIRMED",
                     detail=f"{inventory_type} UPC {game.upc} ticket {scan.ticket_number} "
                            f"seq {seq} activated={scan.activated}"))
    db.commit()
    db.refresh(scan)

    stats = compute_totals(db, session.id, inventory_type)
    return ScanResult(saved=True, scan=ScanOut.model_validate(scan),
                      duplicate_detected=False,
                      message=f"Ticket {scan.ticket_number} ({game.game_name}, "
                              f"${game.denomination}) saved to {inventory_type} inventory.",
                      live_stats=stats)


@router.get("/live-stats")
def live_stats(shift_session_id: int, inventory_type: str = "OPENING",
               db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    session = _get_open_session(db, shift_session_id, user)
    return {
        "OPENING": compute_totals(db, session.id, "OPENING"),
        "CLOSING": compute_totals(db, session.id, "CLOSING"),
    }


@router.get("/")
def list_scans(shift_session_id: int,
               inventory_type: str = Query(None),
               db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    session = _get_open_session(db, shift_session_id, user)
    q = db.query(Scan).filter(Scan.shift_session_id == session.id,
                              Scan.voided == False)  # noqa: E712
    if inventory_type:
        q = q.filter(Scan.inventory_type == inventory_type.upper())
    scans = q.order_by(Scan.scanned_at.desc()).all()
    return [ScanOut.model_validate(s).model_dump(mode="json") for s in scans]


@router.post("/{scan_id}/void")
def void_scan(scan_id: int, body: VoidRequest, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    """Correction without deleting history (Rule 3: audit trail preserved)."""
    scan = db.query(Scan).get(scan_id)
    if not scan or scan.store_id != user.store_id:
        raise HTTPException(status_code=404, detail="Scan not found")
    if scan.voided:
        raise HTTPException(status_code=409, detail="Scan already voided")
    scan.voided = True
    scan.void_reason = body.reason
    db.add(ScanEvent(shift_session_id=scan.shift_session_id, user_id=user.id,
                     event="SCAN_VOIDED",
                     detail=f"scan {scan.id} ticket {scan.ticket_number}: {body.reason}"))
    db.commit()
    return {"ok": True}
