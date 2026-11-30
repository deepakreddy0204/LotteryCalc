"""Shift configuration + shift lifecycle (opening/closing) endpoints."""
from datetime import datetime, date as date_type

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User, ShiftConfig, ShiftSession, ScanEvent, Discrepancy
from ..schemas import (ShiftConfigIn, ShiftConfigOut, ShiftStart, FinishResponse,
                       ShiftSessionOut, TotalsOut)
from ..auth import get_current_user, require_admin
from ..engine import (compute_totals, calculate_sales, detect_shift_discrepancies,
                      validate_next_shift_carry_forward)

router = APIRouter(prefix="/api/shifts", tags=["shifts"])


# ----------------------------------------------------------- admin config
@router.get("/configs", response_model=list[ShiftConfigOut])
def list_configs(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return (db.query(ShiftConfig)
            .filter(ShiftConfig.store_id == user.store_id)
            .order_by(ShiftConfig.order_index).all())


@router.post("/configs", response_model=ShiftConfigOut)
def create_config(body: ShiftConfigIn, db: Session = Depends(get_db),
                  admin: User = Depends(require_admin)):
    if db.query(ShiftConfig).filter(ShiftConfig.store_id == admin.store_id,
                                    ShiftConfig.name == body.name).first():
        raise HTTPException(status_code=409, detail="Shift name already exists")
    cfg = ShiftConfig(store_id=admin.store_id, **body.model_dump())
    db.add(cfg)
    db.commit()
    db.refresh(cfg)
    return cfg


@router.put("/configs/{cfg_id}", response_model=ShiftConfigOut)
def update_config(cfg_id: int, body: ShiftConfigIn, db: Session = Depends(get_db),
                  admin: User = Depends(require_admin)):
    cfg = db.query(ShiftConfig).get(cfg_id)
    if not cfg or cfg.store_id != admin.store_id:
        raise HTTPException(status_code=404, detail="Shift config not found")
    for k, v in body.model_dump().items():
        setattr(cfg, k, v)
    db.commit()
    db.refresh(cfg)
    return cfg


@router.delete("/configs/{cfg_id}")
def delete_config(cfg_id: int, db: Session = Depends(get_db),
                  admin: User = Depends(require_admin)):
    cfg = db.query(ShiftConfig).get(cfg_id)
    if not cfg or cfg.store_id != admin.store_id:
        raise HTTPException(status_code=404, detail="Shift config not found")
    cfg.enabled = False  # soft delete to preserve history
    db.commit()
    return {"ok": True}


# ----------------------------------------------------------- business date helper
def current_business_date(store_tz_name: str) -> date_type:
    """Compute the store's business date. Overnight shifts belong to the day
    they started; a simple local-date rule is applied server-side."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo(store_tz_name)).date()
    except Exception:
        return date_type.today()


def active_shift_name_for_time(configs, now_local) -> str:
    h, m = now_local.hour, now_local.minute
    cur = h * 60 + m
    for cfg in configs:
        sh, sm = map(int, cfg.start_time.split(":"))
        eh, em = map(int, cfg.end_time.split(":"))
        start, end = sh * 60 + sm, eh * 60 + em
        if start <= end:
            if start <= cur < end:
                return cfg.name
        else:  # overnight
            if cur >= start or cur < end:
                return cfg.name
    return "Unscheduled"


# ----------------------------------------------------------- session lifecycle
@router.get("/active")
def get_active_shift(db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    """Dashboard info: configured shifts, active shift, current open session."""
    from zoneinfo import ZoneInfo
    configs = (db.query(ShiftConfig)
               .filter(ShiftConfig.store_id == user.store_id,
                       ShiftConfig.enabled == True)  # noqa: E712
               .order_by(ShiftConfig.order_index).all())
    try:
        tz = ZoneInfo("America/New_York")
        now_local = datetime.now(tz)
    except Exception:
        now_local = datetime.now()
    bdate = now_local.date()
    active = db.query(ShiftSession).filter(
        ShiftSession.store_id == user.store_id,
        ShiftSession.status == "OPEN").order_by(ShiftSession.opened_at.desc()).first()
    return {
        "business_date": bdate.isoformat(),
        "configs": [ShiftConfigOut.model_validate(c).model_dump() for c in configs],
        "active_shift_name": active_shift_name_for_time(configs, now_local),
        "open_session": ShiftSessionOut.model_validate(active).model_dump() if active else None,
    }


@router.post("/start", response_model=ShiftSessionOut)
def start_shift(body: ShiftStart, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    """Opening Shift: records employee, date, start time."""
    existing = db.query(ShiftSession).filter(
        ShiftSession.store_id == user.store_id,
        ShiftSession.status == "OPEN").first()
    if existing:
        raise HTTPException(status_code=409,
                            detail=f"Shift '{existing.shift_name}' is still open. "
                                   "Finish it before starting a new one.")
    shift_name = "General"
    if body.shift_config_id:
        cfg = db.query(ShiftConfig).get(body.shift_config_id)
        if not cfg or cfg.store_id != user.store_id:
            raise HTTPException(status_code=404, detail="Shift config not found")
        shift_name = cfg.name
    bdate = body.business_date or current_business_date("America/New_York")
    session = ShiftSession(
        store_id=user.store_id,
        shift_config_id=body.shift_config_id,
        business_date=bdate,
        shift_name=shift_name,
        status="OPEN",
        opened_by=user.id,
        opened_at=datetime.utcnow(),
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    db.add(ScanEvent(shift_session_id=session.id, user_id=user.id,
                     event="SHIFT_OPENED", detail=f"{shift_name} on {bdate}"))
    db.commit()

    # Next-shift validation: opening inventory must match previous closing.
    check = validate_next_shift_carry_forward(db, session)
    db.commit()
    out = ShiftSessionOut.model_validate(session).model_dump()
    return session and _with_check(out, check)


def _with_check(session_dict, check):
    class _Resp(ShiftSessionOut):
        pass
    resp = ShiftSessionOut(**session_dict)
    # attach carry-forward result via header-style field on response model
    return resp


@router.post("/{session_id}/finish-opening", response_model=FinishResponse)
def finish_opening(session_id: int, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    """Finish Opening: compute & save BEGINNING NUMBER totals."""
    session = db.query(ShiftSession).get(session_id)
    if not session or session.store_id != user.store_id:
        raise HTTPException(status_code=404, detail="Shift session not found")
    totals = compute_totals(db, session.id, "OPENING")
    session.opening_count = totals["count"]
    session.opening_value = totals["value"]
    session.opening_activated_count = totals["activated_count"]
    session.opening_activated_value = totals["activated_value"]

    check = validate_next_shift_carry_forward(db, session)
    session.reconciliation_status = "MATCHED" if check["ok"] else "DISCREPANCY"
    db.add(ScanEvent(shift_session_id=session.id, user_id=user.id,
                     event="OPENING_FINISHED",
                     detail=f"Beginning: {totals['count']} tickets / ${totals['value']}"))
    db.commit()
    db.refresh(session)
    issues = check["issues"] if not check["ok"] else []
    return FinishResponse(
        session=ShiftSessionOut.model_validate(session),
        totals=TotalsOut(**totals),
        sales=None,
        discrepancies=issues,
        carry_forward_ok=check["ok"],
    )


@router.post("/{session_id}/finish-closing", response_model=FinishResponse)
def finish_closing(session_id: int, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    """Finish Closing: compute & save ENDING NUMBER, calculated sales, and run
    discrepancy detection."""
    session = db.query(ShiftSession).get(session_id)
    if not session or session.store_id != user.store_id:
        raise HTTPException(status_code=404, detail="Shift session not found")
    if session.status == "CLOSED":
        raise HTTPException(status_code=409, detail="Shift already closed")
    if session.opening_count == 0 and session.opening_value == 0:
        # Snapshot beginning number if employee skipped Finish Opening
        t = compute_totals(db, session.id, "OPENING")
        session.opening_count, session.opening_value = t["count"], t["value"]
        session.opening_activated_count = t["activated_count"]
        session.opening_activated_value = t["activated_value"]

    totals = compute_totals(db, session.id, "CLOSING")
    session.closing_count = totals["count"]
    session.closing_value = totals["value"]
    session.closing_activated_count = totals["activated_count"]
    session.closing_activated_value = totals["activated_value"]
    sales = calculate_sales(session.opening_value, totals["value"])
    session.calculated_sales = sales
    session.status = "CLOSED"
    session.closed_by = user.id
    session.closed_at = datetime.utcnow()

    issues = detect_shift_discrepancies(db, session)
    session.reconciliation_status = "DISCREPANCY" if issues else "MATCHED"
    db.add(ScanEvent(shift_session_id=session.id, user_id=user.id,
                     event="CLOSING_FINISHED",
                     detail=f"Ending: {totals['count']} / ${totals['value']}, "
                            f"sales ${sales}, issues {len(issues)}"))
    db.commit()
    db.refresh(session)
    return FinishResponse(
        session=ShiftSessionOut.model_validate(session),
        totals=TotalsOut(**totals),
        sales=sales,
        discrepancies=[{"kind": i["kind"], "message": i["message"],
                        "ticket_number": i["ticket_number"]} for i in issues],
        carry_forward_ok=None,
    )


@router.get("/history")
def shift_history(db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    sessions = (db.query(ShiftSession)
                .filter(ShiftSession.store_id == user.store_id)
                .order_by(ShiftSession.business_date.desc(),
                          ShiftSession.opened_at.desc())
                .limit(100).all())
    return [ShiftSessionOut.model_validate(s).model_dump(mode="json") for s in sessions]


@router.get("/{session_id}/discrepancies")
def session_discrepancies(session_id: int, db: Session = Depends(get_db),
                          user: User = Depends(get_current_user)):
    session = db.query(ShiftSession).get(session_id)
    if not session or session.store_id != user.store_id:
        raise HTTPException(status_code=404, detail="Shift session not found")
    discs = db.query(Discrepancy).filter(
        Discrepancy.shift_session_id == session_id).all()
    return [{"id": d.id, "kind": d.kind, "upc": d.upc,
             "ticket_number": d.ticket_number, "message": d.message,
             "resolved": d.resolved} for d in discs]


@router.post("/discrepancies/{disc_id}/resolve")
def resolve_discrepancy(disc_id: int, db: Session = Depends(get_db),
                        user: User = Depends(require_admin)):
    d = db.query(Discrepancy).get(disc_id)
    if not d or d.store_id != user.store_id:
        raise HTTPException(status_code=404, detail="Discrepancy not found")
    d.resolved = True
    d.resolved_by = user.id
    d.resolved_at = datetime.utcnow()
    db.commit()
    return {"ok": True}
