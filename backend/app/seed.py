from datetime import UTC, datetime, timedelta
import os

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import Criterion, Engagement, EngagementMember, Evidence, User
from app.security import hash_password
from app.services.audit import log

ENGAGEMENT_NAME = "Northwind Retail Ltd (fictional)"


def seed_data(db: Session) -> None:
    seed_password = os.environ.get("OSAA_DEMO_PASSWORD")
    if not seed_password:
        raise RuntimeError("Set OSAA_DEMO_PASSWORD to seed demo users.")

    users: dict[str, User] = {}
    seed_users = (
        ("admin@osaa.local", "OSAA Demo Admin", "admin"),
        ("lead@osaa.local", "OSAA Demo Lead Assessor", "lead_assessor"),
        ("assessor@osaa.local", "OSAA Demo Assessor", "assessor"),
        ("outsider@osaa.local", "OSAA Demo Outsider", "assessor"),
    )

    for email, full_name, role in seed_users:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(
                email=email,
                full_name=full_name,
                password_hash=hash_password(seed_password),
                role=role,
                is_active=True,
            )
            db.add(user)
            db.flush()
            actor = users.get("admin@osaa.local", user)
            log(db, actor, "seed_create", "user", str(user.id), email=email, role=role)
        users[email] = user

    for index in range(1, 4):
        requirement_id = f"TBD-{index:02d}"
        criterion = db.scalar(select(Criterion).where(Criterion.requirement_id == requirement_id))
        if criterion is None:
            db.add(
                Criterion(
                    standard_version="4.0.1",
                    requirement_id=requirement_id,
                    title=f"Placeholder criterion {index}",
                    assessment_question="",
                )
            )
    db.flush()

    lead = users["lead@osaa.local"]
    assessor = users["assessor@osaa.local"]

    engagement = db.scalar(select(Engagement).where(Engagement.client_name == ENGAGEMENT_NAME))
    if engagement is None:
        today = datetime.now(UTC).date()
        engagement = Engagement(
            client_name=ENGAGEMENT_NAME,
            location="Fictional onsite location",
            purpose="PCI DSS v4.0.1 onsite assessment",
            scope="Fictional payment card environment and supporting systems.",
            start_date=today,
            end_date=today + timedelta(days=2),
            ai_consent=True,
            ai_consent_date=datetime.now(UTC),
            status="active",
            created_by=lead.id,
        )
        db.add(engagement)
        db.flush()
        log(
            db,
            lead,
            "seed_create",
            "engagement",
            str(engagement.id),
            engagement_id=engagement.id,
        )

    for member_user, role in ((lead, "lead"), (assessor, "assessor")):
        membership = db.scalar(
            select(EngagementMember).where(
                EngagementMember.engagement_id == engagement.id,
                EngagementMember.user_id == member_user.id,
            )
        )
        if membership is None:
            membership = EngagementMember(
                engagement_id=engagement.id,
                user_id=member_user.id,
                role=role,
            )
            db.add(membership)
            db.flush()
            log(
                db,
                lead,
                "seed_create",
                "engagement_member",
                str(membership.id),
                engagement_id=engagement.id,
                user_id=member_user.id,
                role=role,
            )

    seed_evidence = (
        {
            "type": "interview",
            "title": "Interview: password changes",
            "source_person": "Fictional IT administrator",
            "source_role": "IT administrator",
            "notes": "Discussed how password changes are requested, approved, and recorded.",
        },
        {
            "type": "document",
            "title": "Password and authentication policy",
            "doc_reference": "POL-AUTH-001",
            "notes": "Fictional policy document reviewed during the onsite assessment.",
        },
        {
            "type": "record",
            "title": "Firewall change log",
            "doc_reference": "FW-CHANGE-001",
            "notes": "Fictional record of firewall rule changes and approvals.",
        },
    )
    for evidence_data in seed_evidence:
        title = evidence_data["title"]
        evidence = db.scalar(
            select(Evidence).where(
                Evidence.engagement_id == engagement.id,
                Evidence.title == title,
            )
        )
        if evidence is None:
            evidence = Evidence(
                engagement_id=engagement.id,
                collected_at=datetime.now(UTC),
                collected_by=assessor.id,
                **evidence_data,
            )
            db.add(evidence)
            db.flush()
            log(
                db,
                assessor,
                "seed_create",
                "evidence",
                str(evidence.id),
                engagement_id=engagement.id,
                evidence_type=evidence.type,
            )


def main() -> None:
    if os.environ.get("APP_ENV", "development") == "production":
        raise RuntimeError("Refusing to seed demo users in production.")
    with SessionLocal.begin() as db:
        seed_data(db)


if __name__ == "__main__":
    main()
