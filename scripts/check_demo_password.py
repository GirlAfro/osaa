import os, hashlib
from app.models import User
from app.security import verify_password
try:
    from app.database import SessionLocal
except ImportError:
    from app.db import SessionLocal

pw = os.environ.get("OSAA_DEMO_PASSWORD", "")
fp = hashlib.sha256(pw.encode()).hexdigest()[:8]
print(f"Container password length: {len(pw)}  fingerprint: {fp}")

with SessionLocal() as db:
    u = db.query(User).filter(User.email == "lead@osaa.local").first()
    if not u:
        print("User lead@osaa.local NOT FOUND")
    else:
        print(f"User found, active: {u.is_active}")
        print(f"Container password matches database: {verify_password(pw, u.password_hash)}")