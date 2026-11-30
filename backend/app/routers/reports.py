"""Reporting endpoints: JSON preview, PDF download, Excel export.

The mobile app fetches the file bytes and hands them to the native print
dialog (expo-print / ViewShot) or share/download. Network printers receive the
same PDF via AirPrint/Google Cloud Print-compatible services.
"""
from datetime import date as date_type

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User, ShiftSession
from ..auth import get_current_user
from ..reports import (build_detailed_data, build_summary_data, build_daily_data,
                       render_pdf, render_xlsx)

router = APIRouter(prefix="/api/reports", tags=["reports"])


def _get_session(db, session_id, user) -> ShiftSession:
    s = db.query(ShiftSession).get(session_id)
    if not s or s.store_id != user.store_id:
        raise HTTPException(status_code=404, detail="Shift session not found")
    return s


@router.get("/detailed")
def detailed(shift_session_id: int,
             inventory_type: str = Query(None),
             fmt: str = Query("json", pattern="^(json|pdf|xlsx)$"),
             db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    s = _get_session(db, shift_session_id, user)
    data = build_detailed_data(db, s, inventory_type.upper() if inventory_type else None)
    data["shift_name"] = s.shift_name
    data["business_date"] = s.business_date.isoformat()
    if fmt == "json":
        return data
    if fmt == "pdf":
        return Response(render_pdf("detailed", data), media_type="application/pdf",
                        headers={"Content-Disposition":
                                 f"attachment; filename=detailed_shift{s.id}.pdf"})
    return Response(render_xlsx("detailed", data),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition":
                             f"attachment; filename=detailed_shift{s.id}.xlsx"})


@router.get("/summary")
def summary(shift_session_id: int,
            fmt: str = Query("json", pattern="^(json|pdf|xlsx)$"),
            db: Session = Depends(get_db),
            user: User = Depends(get_current_user)):
    s = _get_session(db, shift_session_id, user)
    data = build_summary_data(db, s)
    if fmt == "json":
        return data
    if fmt == "pdf":
        return Response(render_pdf("summary", data), media_type="application/pdf",
                        headers={"Content-Disposition":
                                 f"attachment; filename=summary_shift{s.id}.pdf"})
    return Response(render_xlsx("summary", data),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition":
                             f"attachment; filename=summary_shift{s.id}.xlsx"})


@router.get("/daily")
def daily(business_date: str = Query(..., description="YYYY-MM-DD"),
          fmt: str = Query("json", pattern="^(json|pdf|xlsx)$"),
          db: Session = Depends(get_db),
          user: User = Depends(get_current_user)):
    try:
        d = date_type.fromisoformat(business_date)
    except ValueError:
        raise HTTPException(status_code=422, detail="business_date must be YYYY-MM-DD")
    data = build_daily_data(db, user.store_id, d)
    if fmt == "json":
        return data
    if fmt == "pdf":
        return Response(render_pdf("daily", data), media_type="application/pdf",
                        headers={"Content-Disposition":
                                 f"attachment; filename=daily_{business_date}.pdf"})
    return Response(render_xlsx("daily", data),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition":
                             f"attachment; filename=daily_{business_date}.xlsx"})
