"""Seed the database with a demo store, admin/employee users, default 3 shifts
and a few registered lottery UPCs. Idempotent: safe to run multiple times.

Usage: python -m scripts.seed   (from the backend/ directory)
"""
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.database import Base, engine, SessionLocal  # noqa: E402
from app.models import Store, User, ShiftConfig, GameUpc  # noqa: E402
from app.auth import hash_password  # noqa: E402

Base.metadata.create_all(bind=engine)
db = SessionLocal()

# --- Store ---
store = db.query(Store).first()
if not store:
    store = Store(name="Corner Mart #21", address="123 Main St",
                  timezone="America/New_York")
    db.add(store)
    db.flush()
    print(f"Created store: {store.name}")

# --- Users ---
def ensure_user(username, full_name, password, role):
    u = db.query(User).filter(User.username == username).first()
    if not u:
        u = User(store_id=store.id, username=username, full_name=full_name,
                 password_hash=hash_password(password), role=role)
        db.add(u)
        print(f"Created {role}: {username} / {password}")
    return u

admin = ensure_user("admin", "Alice Admin", "admin123", "admin")
ensure_user("jdoe", "John Doe", "emp123", "employee")
ensure_user("msmith", "Mary Smith", "emp123", "employee")

# --- Default 3 shifts (admin can configure 2-5 in Settings) ---
default_shifts = [
    ("Morning", "06:00", "14:00", False, 0),
    ("Afternoon", "14:00", "22:00", False, 1),
    ("Night", "22:00", "06:00", True, 2),
]
for name, st, en, overnight, idx in default_shifts:
    if not db.query(ShiftConfig).filter(ShiftConfig.store_id == store.id,
                                        ShiftConfig.name == name).first():
        db.add(ShiftConfig(store_id=store.id, name=name, start_time=st,
                           end_time=en, overnight=overnight, order_index=idx))
        print(f"Created shift: {name} {st}-{en}")

# --- Registered lottery game UPCs ---
games = [
    ("074559001234", "Powerball", 2.00),
    ("074559002233", "Mega Millions", 5.00),
    ("074559003344", "Lucky Day", 1.00),
    ("074559004455", "Cash 5", 1.00),
    ("074559005566", "Pick 3", 0.50),
    ("074559006677", "Scratch Deluxe", 10.00),
]
for upc, gname, denom in games:
    if not db.query(GameUpc).filter(GameUpc.upc == upc).first():
        db.add(GameUpc(upc=upc, game_name=gname, denomination=denom,
                       created_by=admin.id))
        print(f"Registered UPC: {upc} -> {gname} (${denom})")

db.commit()
print("Seed complete.")
