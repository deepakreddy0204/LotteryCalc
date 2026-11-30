"""Report generation: detailed ticket report, summary report, daily consolidated.

Formats: JSON (in-app preview), PDF (reportlab), XLSX (openpyxl).
"""
from datetime import datetime, date as date_type
from decimal import Decimal
from io import BytesIO
from typing import Optional, List, Dict

from sqlalchemy.orm import Session

from .models import (Store, User, Scan, ShiftSession, Discrepancy, GameUpc)
from .engine import compute_totals, calculate_sales

KIND_LABELS = {
    "MISSING_AT_CLOSING": "Missing at closing",
    "UNEXPECTED_TICKET": "Unexpected additional ticket",
    "ACTIVATION_CHANGED": "Activation status changed",
    "NEXT_SHIFT_MISMATCH": "Shift carry-forward mismatch",
    "VALUE_MISMATCH": "Value mismatch",
}


def _money(v) -> str:
    return f"${Decimal(str(v or 0)):,.2f}"


# ---------------------------------------------------------------- data builders
def build_detailed_data(db: Session, session: ShiftSession,
                        inventory_type: Optional[str] = None) -> Dict:
    q = db.query(Scan).filter(Scan.shift_session_id == session.id,
                              Scan.voided == False)  # noqa: E712
    if inventory_type:
        q = q.filter(Scan.inventory_type == inventory_type)
    scans = q.order_by(Scan.scanned_at, Scan.id).all()
    employee_names = {u.id: u.full_name for u in db.query(User).all()}

    rows = []
    for i, s in enumerate(scans, start=1):
        rows.append({
            "no": i,
            "inventory_type": s.inventory_type,
            "upc": s.upc,
            "ticket_number": s.ticket_number,
            "game_name": s.game_name,
            "value": float(s.denomination),
            "activated": bool(s.activated),
            "time": s.scanned_at.strftime("%Y-%m-%d %H:%M:%S") if s.scanned_at else "",
            "employee": employee_names.get(s.employee_id, str(s.employee_id)),
            "flag": s.flag or "",
        })
    return {"rows": rows,
            "total_value": float(sum(Decimal(str(r["value"])) for r in rows))}


def build_summary_data(db: Session, session: ShiftSession) -> Dict:
    store = db.query(Store).get(session.store_id)
    opener = db.query(User).get(session.opened_by) if session.opened_by else None
    closer = db.query(User).get(session.closed_by) if session.closed_by else None
    opening = compute_totals(db, session.id, "OPENING")
    closing = compute_totals(db, session.id, "CLOSING")
    sales = calculate_sales(opening["value"], closing["value"])
    discs = (db.query(Discrepancy)
             .filter(Discrepancy.shift_session_id == session.id)
             .order_by(Discrepancy.created_at).all())
    return {
        "store_name": store.name if store else "",
        "business_date": session.business_date.isoformat(),
        "shift_name": session.shift_name,
        "status": session.status,
        "opening_employee": opener.full_name if opener else "-",
        "closing_employee": closer.full_name if closer else "-",
        "opened_at": session.opened_at.strftime("%Y-%m-%d %H:%M") if session.opened_at else "-",
        "closed_at": session.closed_at.strftime("%Y-%m-%d %H:%M") if session.closed_at else "-",
        "beginning": opening,
        "ending": closing,
        "calculated_sales": float(sales),
        "count_difference": opening["count"] - closing["count"],
        "discrepancies": [{
            "kind": d.kind,
            "kind_label": KIND_LABELS.get(d.kind, d.kind),
            "ticket_number": d.ticket_number or "-",
            "upc": d.upc or "-",
            "message": d.message or "",
            "resolved": bool(d.resolved),
        } for d in discs],
    }


def build_daily_data(db: Session, store_id: int, business_date: date_type) -> Dict:
    sessions = (db.query(ShiftSession)
                .filter(ShiftSession.store_id == store_id,
                        ShiftSession.business_date == business_date)
                .order_by(ShiftSession.opened_at).all())
    store = db.query(Store).get(store_id)
    shift_rows = []
    total_sales = Decimal("0.00")
    for s in sessions:
        begin = compute_totals(db, s.id, "OPENING")
        end = compute_totals(db, s.id, "CLOSING")
        sales = calculate_sales(begin["value"], end["value"])
        total_sales += sales
        shift_rows.append({
            "shift_name": s.shift_name,
            "status": s.status,
            "beginning_count": begin["count"],
            "beginning_value": float(begin["value"]),
            "ending_count": end["count"],
            "ending_value": float(end["value"]),
            "sales": float(sales),
            "reconciliation_status": s.reconciliation_status,
        })
    last_closing = compute_totals(db, sessions[-1].id, "CLOSING") if sessions else \
        {"count": 0, "value": Decimal("0"), "activated_count": 0,
         "activated_value": Decimal("0"), "nonactivated_count": 0,
         "nonactivated_value": Decimal("0")}
    discs = (db.query(Discrepancy)
             .filter(Discrepancy.store_id == store_id,
                     Discrepancy.business_date == business_date)
             .order_by(Discrepancy.created_at).all())
    return {
        "store_name": store.name if store else "",
        "business_date": business_date.isoformat(),
        "shifts": shift_rows,
        "total_daily_sales": float(total_sales.quantize(Decimal("0.01"))),
        "final_closing_inventory": {**last_closing,
                                    "value": float(last_closing["value"]),
                                    "activated_value": float(last_closing["activated_value"]),
                                    "nonactivated_value": float(last_closing["nonactivated_value"])},
        "discrepancies": [{
            "kind": d.kind,
            "kind_label": KIND_LABELS.get(d.kind, d.kind),
            "shift_id": d.shift_session_id,
            "ticket_number": d.ticket_number or "-",
            "message": d.message or "",
            "resolved": bool(d.resolved),
        } for d in discs],
    }


# ---------------------------------------------------------------- PDF renderers
def _mini(styles):
    """reportlab's default stylesheet has no 'Mini'; derive a small style."""
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.enums import TA_LEFT
    if "LotteryMini" not in styles.byName:
        styles.add(ParagraphStyle(name="LotteryMini", parent=styles["Normal"],
                                  fontSize=8, leading=10, alignment=TA_LEFT))
    return styles["LotteryMini"]

def _pdf_table(story, headers: List[str], rows: List[List[str]], widths=None):
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Table, TableStyle, Paragraph
    styles = getSampleStyleSheet()
    data = [[Paragraph(f"<b>{h}</b>", _mini(styles)) for h in headers]]
    for r in rows:
        data.append([Paragraph(str(c), _mini(styles)) for c in r])
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3a5f")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f2f5f9")]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
    ]))
    story.append(t)


def _pdf_header(story, title: str, subtitle: str):
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, Spacer
    from reportlab.lib.units import mm
    styles = getSampleStyleSheet()
    story.append(Paragraph(title, styles["Title"]))
    story.append(Paragraph(subtitle, styles["Normal"]))
    story.append(Paragraph(f"Generated: {datetime.now():%Y-%m-%d %H:%M}", _mini(styles)))
    story.append(Spacer(1, 6 * mm))


def render_pdf(report_type: str, data: Dict) -> bytes:
    from reportlab.lib.pagesizes import letter
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm

    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter,
                            topMargin=15 * mm, bottomMargin=15 * mm)
    styles = getSampleStyleSheet()
    story = []

    if report_type == "detailed":
        _pdf_header(story, "Lottery Ticket Detail Report",
                    f"Shift: {data.get('shift_name','')} — {data.get('business_date','')}")
        headers = ["No", "Type", "UPC", "Ticket #", "Game", "Value", "Act.", "Time", "Employee"]
        rows = [[r["no"], r["inventory_type"], r["upc"], r["ticket_number"],
                 r["game_name"], _money(r["value"]), "YES" if r["activated"] else "NO",
                 r["time"], r["employee"]] for r in data["rows"]]
        _pdf_table(story, headers, rows,
                   widths=[8 * mm, 16 * mm, 24 * mm, 24 * mm, 30 * mm, 16 * mm,
                           12 * mm, 34 * mm, 28 * mm])
        story.append(Spacer(1, 4 * mm))
        story.append(Paragraph(f"<b>Total scanned value: {_money(data['total_value'])}</b>",
                               styles["Normal"]))

    elif report_type == "summary":
        _pdf_header(story, "Shift Summary Report",
                    f"{data['store_name']} — {data['business_date']} — {data['shift_name']}")
        kv = [
            ["Opening employee / time", f"{data['opening_employee']} @ {data['opened_at']}"],
            ["Closing employee / time", f"{data['closing_employee']} @ {data['closed_at']}"],
            ["Beginning count / value", f"{data['beginning']['count']} / {_money(data['beginning']['value'])}"],
            ["Beginning activated", f"{data['beginning']['activated_count']} / {_money(data['beginning']['activated_value'])}"],
            ["Ending count / value", f"{data['ending']['count']} / {_money(data['ending']['value'])}"],
            ["Ending activated", f"{data['ending']['activated_count']} / {_money(data['ending']['activated_value'])}"],
            ["Calculated Sales (Begin − End)", _money(data["calculated_sales"])],
            ["Ticket count difference", str(data["count_difference"])],
        ]
        _pdf_table(story, ["Field", "Value"], kv, widths=[60 * mm, 110 * mm])
        story.append(Spacer(1, 4 * mm))
        story.append(Paragraph("<b>Discrepancies & Alerts</b>", styles["Normal"]))
        if data["discrepancies"]:
            drows = [[d["kind_label"], d["ticket_number"], d["upc"],
                      "Resolved" if d["resolved"] else "Open", d["message"]]
                     for d in data["discrepancies"]]
            _pdf_table(story, ["Type", "Ticket #", "UPC", "Status", "Detail"], drows,
                       widths=[30 * mm, 22 * mm, 22 * mm, 16 * mm, 80 * mm])
        else:
            story.append(Paragraph("None detected.", _mini(styles)))

    elif report_type == "daily":
        _pdf_header(story, "Daily Consolidated Lottery Report",
                    f"{data['store_name']} — {data['business_date']}")
        srows = [[s["shift_name"], s["status"],
                  f"{s['beginning_count']} / {_money(s['beginning_value'])}",
                  f"{s['ending_count']} / {_money(s['ending_value'])}",
                  _money(s["sales"]), s["reconciliation_status"]]
                 for s in data["shifts"]]
        _pdf_table(story, ["Shift", "Status", "Beginning (cnt/$)", "Ending (cnt/$)",
                           "Sales", "Recon."], srows,
                   widths=[28 * mm, 18 * mm, 36 * mm, 36 * mm, 22 * mm, 24 * mm])
        story.append(Spacer(1, 4 * mm))
        fc = data["final_closing_inventory"]
        story.append(Paragraph(
            f"<b>Total daily sales:</b> {_money(data['total_daily_sales'])}<br/>"
            f"<b>Final closing inventory:</b> {fc['count']} tickets / {_money(fc['value'])} "
            f"(activated {_money(fc['activated_value'])})", styles["Normal"]))
        story.append(Spacer(1, 3 * mm))
        story.append(Paragraph("<b>Daily Discrepancies</b>", styles["Normal"]))
        if data["discrepancies"]:
            drows = [[d["kind_label"], d["ticket_number"],
                      "Resolved" if d["resolved"] else "Open", d["message"]]
                     for d in data["discrepancies"]]
            _pdf_table(story, ["Type", "Ticket #", "Status", "Detail"], drows,
                       widths=[32 * mm, 24 * mm, 18 * mm, 100 * mm])
        else:
            story.append(Paragraph("None detected.", _mini(styles)))

    doc.build(story)
    return buf.getvalue()


# ------------------------------------------------------------- Excel renderer
def render_xlsx(report_type: str, data: Dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment

    wb = Workbook()
    ws = wb.active
    header_font = Font(bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor="1F3A5F")

    def write_sheet(sheet, headers, rows, title):
        sheet.append([title])
        sheet["A1"].font = Font(bold=True, size=14)
        sheet.append([])
        sheet.append(headers)
        for c in range(1, len(headers) + 1):
            cell = sheet.cell(row=3, column=c)
            cell.font = header_font
            cell.fill = fill
            cell.alignment = Alignment(horizontal="center")
        for r in rows:
            sheet.append(r)

    if report_type == "detailed":
        ws.title = "Detailed Tickets"
        write_sheet(ws,
                    ["No", "Type", "UPC", "Ticket Number", "Game Name", "Value",
                     "Activated", "Scanned At", "Employee", "Flag"],
                    [[r["no"], r["inventory_type"], r["upc"], r["ticket_number"],
                      r["game_name"], r["value"], "YES" if r["activated"] else "NO",
                      r["time"], r["employee"], r["flag"]] for r in data["rows"]],
                    f"Lottery Ticket Detail — {data.get('shift_name','')} {data.get('business_date','')}")
        ws.append([])
        ws.append(["Total scanned value", data["total_value"]])
        ws.cell(row=ws.max_row, column=1).font = Font(bold=True)

    elif report_type == "summary":
        ws.title = "Shift Summary"
        b, e = data["beginning"], data["ending"]
        rows = [
            ["Store", data["store_name"]],
            ["Business Date", data["business_date"]],
            ["Shift", data["shift_name"]],
            ["Opening Employee", data["opening_employee"]],
            ["Opened At", data["opened_at"]],
            ["Closing Employee", data["closing_employee"]],
            ["Closed At", data["closed_at"]],
            ["Beginning Count", b["count"]],
            ["Beginning Value", float(b["value"])],
            ["Beginning Activated Value", float(b["activated_value"])],
            ["Ending Count", e["count"]],
            ["Ending Value", float(e["value"])],
            ["Ending Activated Value", float(e["activated_value"])],
            ["Calculated Sales", data["calculated_sales"]],
            ["Count Difference", data["count_difference"]],
        ]
        write_sheet(ws, ["Field", "Value"], rows,
                    f"Shift Summary — {data['business_date']} {data['shift_name']}")
        ws2 = wb.create_sheet("Discrepancies")
        write_sheet(ws2, ["Type", "Ticket #", "UPC", "Status", "Detail"],
                    [[d["kind_label"], d["ticket_number"], d["upc"],
                      "Resolved" if d["resolved"] else "Open", d["message"]]
                     for d in data["discrepancies"]], "Discrepancies & Alerts")

    elif report_type == "daily":
        ws.title = "Daily Consolidated"
        rows = [[s["shift_name"], s["status"], s["beginning_count"], s["beginning_value"],
                 s["ending_count"], s["ending_value"], s["sales"], s["reconciliation_status"]]
                for s in data["shifts"]]
        write_sheet(ws, ["Shift", "Status", "Begin Count", "Begin Value", "End Count",
                         "End Value", "Sales", "Reconciliation"], rows,
                    f"Daily Report — {data['store_name']} {data['business_date']}")
        ws.append([])
        ws.append(["TOTAL DAILY SALES", data["total_daily_sales"]])
        ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
        fc = data["final_closing_inventory"]
        ws.append(["Final Closing Inventory Count", fc["count"]])
        ws.append(["Final Closing Inventory Value", fc["value"]])
        ws2 = wb.create_sheet("Discrepancies")
        write_sheet(ws2, ["Type", "Ticket #", "Status", "Detail"],
                    [[d["kind_label"], d["ticket_number"],
                      "Resolved" if d["resolved"] else "Open", d["message"]]
                     for d in data["discrepancies"]], "Daily Discrepancies")

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
