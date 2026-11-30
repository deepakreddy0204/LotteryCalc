"""End-to-end workflow test of the full scan/shift/reconciliation pipeline."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi.testclient import TestClient
from app.main import app

c = TestClient(app)

def hdr(tok): return {"Authorization": f"Bearer {tok}"}

# 1. Login
r = c.post("/api/auth/login", json={"username": "jdoe", "password": "emp123"})
assert r.status_code == 200, r.text
tok = r.json()["access_token"]
print("login OK")

# bad login rejected
assert c.post("/api/auth/login", json={"username": "jdoe", "password": "x"}).status_code == 401

# 2. Start shift (Morning)
r = c.get("/api/shifts/configs", headers=hdr(tok))
cfg = [x for x in r.json() if x["name"] == "Morning"][0]
r = c.post("/api/shifts/start", json={"shift_config_id": cfg["id"]}, headers=hdr(tok))
assert r.status_code == 200, r.text
sid = r.json()["id"]
print("shift started:", sid)

# only one open shift allowed
assert c.post("/api/shifts/start", json={}, headers=hdr(tok)).status_code == 409

# 3. UPC lookup
r = c.get("/api/scans/upc/lookup", params={"upc": "074559001234"}, headers=hdr(tok))
assert r.json()["found"] and r.json()["game_name"] == "Powerball"
r = c.get("/api/scans/upc/lookup", params={"upc": "999999999999"}, headers=hdr(tok))
assert not r.json()["found"]
print("upc lookup OK")

# 4. Confirm scans (opening) — ticket numbers as if OCR-confirmed
def scan(upc, tno, act=True, dup=False, inv="OPENING"):
    return c.post("/api/scans/confirm", json={
        "shift_session_id": sid, "inventory_type": inv, "upc": upc,
        "ticket_number": tno, "activated": act, "confirm_duplicate": dup,
        "ocr_confidence": 0.9}, headers=hdr(tok))

for i in range(5):
    r = scan("074559001234", f"1000{i}", i % 2 == 0)
    assert r.json()["saved"], r.text
for i in range(3):
    r = scan("074559002233", f"2000{i}", True)
    assert r.json()["saved"]

# duplicate not silently counted
r = scan("074559001234", "10000")
assert r.json()["saved"] is False and r.json()["duplicate_detected"] is True
# legitimate second physical ticket after confirmation
r = scan("074559001234", "10000", True, dup=True)
assert r.json()["saved"] and r.json()["scan"]["seq"] == 2
print("duplicate handling OK")

# live stats
stats = r.json()["live_stats"]
assert stats["count"] == 9
assert float(stats["value"]) == 5*2 + 3*5 + 2   # 10+15+2? seq2 Powerball adds $2 -> wait
# recount: 5 powerball($2)=10, 3 mega($5)=15, dup powerball($2)=2 => 27
assert float(stats["value"]) == 27.0, stats
print("live stats OK:", stats)

# no partial save: empty ticket number rejected
r = c.post("/api/scans/confirm", json={
    "shift_session_id": sid, "inventory_type": "OPENING", "upc": "074559001234",
    "ticket_number": "", "activated": True}, headers=hdr(tok))
assert r.status_code == 422
# unregistered UPC rejected
r = scan("888888888888", "30000")
assert r.status_code == 422
print("strict rules enforced OK")

# 5. Finish opening -> Beginning Number
r = c.post(f"/api/shifts/{sid}/finish-opening", headers=hdr(tok))
assert r.status_code == 200, r.text
fo = r.json()
assert fo["totals"]["count"] == 9 and float(fo["totals"]["value"]) == 27.0
print("beginning number saved:", fo["totals"])

# 6. Closing scans: 10000 & 20000 sold (missing), one activation changed
for tno, act in [("10001", True), ("10002", True), ("10003", True), ("10004", True),
                 ("20001", True), ("20002", True), ("10000", True)]:
    rr = scan("074559001234" if tno.startswith("1") else "074559002233",
              tno, act, inv="CLOSING")
    assert rr.json()["saved"], rr.text
rr = scan("074559006677", "99999", True, inv="CLOSING")  # unexpected ticket
assert rr.json()["saved"]

r = c.post(f"/api/shifts/{sid}/finish-closing", headers=hdr(tok))
assert r.status_code == 200, r.text
fc = r.json()
sales = float(fc["sales"])
# beginning 27.00 - ending (4*2 + 1*2(dup seq? closing has only 10000 once)=... compute)
end_val = 4*2 + 2 + 2*5 + 10  # 10001-10004=$8, 10000=$2, 20001/20002=$10, scratch=$10 => 30
assert float(fc["totals"]["value"]) == end_val, fc["totals"]
assert sales == round(27.0 - end_val, 2), (sales, 27.0 - end_val)
kinds = [d["kind"] for d in fc["discrepancies"]]
assert "MISSING_AT_CLOSING" in kinds      # 20000 missing
assert "UNEXPECTED_TICKET" in kinds       # 99999
assert "ACTIVATION_CHANGED" in kinds      # 10000 opened non-activated? (i%2==0 -> 10000 activated True at opening) 
print("closing + sales + discrepancies OK:", kinds, "sales=", sales)

# 7. Next shift carry-forward validation
r = c.post("/api/shifts/start", json={"shift_config_id": cfg["id"]}, headers=hdr(tok))
sid2 = r.json()["id"]
# opening inventory of shift 2 doesn't match closing of shift 1 -> finish-opening flags it
r = c.post(f"/api/shifts/{sid2}/finish-opening", headers=hdr(tok))
fo2 = r.json()
assert fo2["carry_forward_ok"] is False and len(fo2["discrepancies"]) > 0
print("next-shift mismatch detected OK:", len(fo2["discrepancies"]), "issues")

# 8. Reports
r = c.get("/api/reports/summary", params={"shift_session_id": sid, "fmt": "json"}, headers=hdr(tok))
assert r.status_code == 200 and r.json()["calculated_sales"] == sales
bdate = r.json()["business_date"]
r = c.get("/api/reports/summary", params={"shift_session_id": sid, "fmt": "pdf"}, headers=hdr(tok))
assert r.status_code == 200 and r.content[:4] == b"%PDF"
r = c.get("/api/reports/detailed", params={"shift_session_id": sid, "fmt": "xlsx"}, headers=hdr(tok))
assert r.status_code == 200 and r.content[:2] == b"PK"
r = c.get("/api/reports/daily", params={"business_date": bdate, "fmt": "pdf"}, headers=hdr(tok))
assert r.status_code == 200 and r.content[:4] == b"%PDF"
r = c.get("/api/reports/daily", params={"business_date": bdate, "fmt": "json"}, headers=hdr(tok))
dj = r.json()
assert "total_daily_sales" in dj and len(dj["shifts"]) >= 1
print("reports (json/pdf/xlsx) OK; daily total sales =", dj["total_daily_sales"])

# 9. Admin-only guard: employee cannot register UPC
r = c.post("/api/scans/upc/register", json={"upc": "111", "game_name": "X", "denomination": 1}, headers=hdr(tok))
assert r.status_code == 403
ra = c.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).json()["access_token"]
r = c.post("/api/scans/upc/register", json={"upc": "074559009999", "game_name": "New Game", "denomination": 3}, headers=hdr(ra))
assert r.status_code == 200
print("role guards OK")

print("\nALL BACKEND WORKFLOW TESTS PASSED ✔")
