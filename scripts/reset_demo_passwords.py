import os
from app.models import User
from app.security import hash_password, verify_password

try:
    from app.database import SessionLocal
except ImportError:
    from app.db import SessionLocal

pw = os.environ.get("OSAA_DEMO_PASSWORD")
if not pw:
    raise SystemExit("OSAA_DEMO_PASSWORD is not set in the container.")
print(f"Password length seen in container: {len(pw)}")

with SessionLocal() as db:
    users = db.query(User).filter(User.email.like("%@osaa.local")).all()
    for u in users:
        u.password_hash = hash_password(pw)
        print(f"Updated: {u.email}")
    db.commit()
    for u in users:
        print(f"Check {u.email}: {verify_password(pw, u.password_hash)}")
