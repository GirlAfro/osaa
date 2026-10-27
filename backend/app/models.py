from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.database import Base


def utc_now() -> datetime:
    return datetime.now(UTC)


observation_evidence = Table(
    "observation_evidence",
    Base.metadata,
    Column("observation_id", ForeignKey("observations.id", ondelete="CASCADE"), primary_key=True),
    Column("evidence_id", ForeignKey("evidence.id", ondelete="CASCADE"), primary_key=True),
)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(30), default="assessor")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    created_engagements: Mapped[list["Engagement"]] = relationship(
        back_populates="creator", foreign_keys="Engagement.created_by"
    )
    memberships: Mapped[list["EngagementMember"]] = relationship(back_populates="user")
    collected_evidence: Mapped[list["Evidence"]] = relationship(
        back_populates="collector", foreign_keys="Evidence.collected_by"
    )
    uploaded_attachments: Mapped[list["Attachment"]] = relationship(
        back_populates="uploader", foreign_keys="Attachment.uploaded_by"
    )
    created_observations: Mapped[list["Observation"]] = relationship(
        back_populates="creator", foreign_keys="Observation.created_by"
    )
    approved_observations: Mapped[list["Observation"]] = relationship(
        back_populates="approver", foreign_keys="Observation.approved_by"
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(back_populates="user")

    @validates("email")
    def normalize_email(self, key: str, value: str) -> str:
        return value.strip().lower()


class Engagement(Base):
    __tablename__ = "engagements"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_name: Mapped[str] = mapped_column(String(255))
    location: Mapped[str] = mapped_column(String(255))
    purpose: Mapped[str] = mapped_column(Text)
    scope: Mapped[str] = mapped_column(Text)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    ai_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    ai_consent_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="planned")
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    creator: Mapped[User] = relationship(back_populates="created_engagements", foreign_keys=[created_by])
    members: Mapped[list["EngagementMember"]] = relationship(
        back_populates="engagement", cascade="all, delete-orphan"
    )
    evidence: Mapped[list["Evidence"]] = relationship(
        back_populates="engagement", cascade="all, delete-orphan"
    )
    observations: Mapped[list["Observation"]] = relationship(
        back_populates="engagement", cascade="all, delete-orphan"
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(back_populates="engagement")


class EngagementMember(Base):
    __tablename__ = "engagement_members"
    __table_args__ = (UniqueConstraint("engagement_id", "user_id", name="uq_engagement_members_engagement_user"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    engagement_id: Mapped[int] = mapped_column(ForeignKey("engagements.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    role: Mapped[str] = mapped_column(String(20))

    engagement: Mapped[Engagement] = relationship(back_populates="members")
    user: Mapped[User] = relationship(back_populates="memberships")


class Evidence(Base):
    __tablename__ = "evidence"

    id: Mapped[int] = mapped_column(primary_key=True)
    engagement_id: Mapped[int] = mapped_column(ForeignKey("engagements.id", ondelete="CASCADE"))
    type: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(255))
    source_person: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_role: Mapped[str | None] = mapped_column(String(255), nullable=True)
    doc_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    collected_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    engagement: Mapped[Engagement] = relationship(back_populates="evidence")
    collector: Mapped[User] = relationship(back_populates="collected_evidence", foreign_keys=[collected_by])
    attachments: Mapped[list["Attachment"]] = relationship(
        back_populates="evidence", cascade="all, delete-orphan"
    )
    observations: Mapped[list["Observation"]] = relationship(
        secondary=observation_evidence, back_populates="evidence"
    )


class Attachment(Base):
    __tablename__ = "attachments"
    __table_args__ = (CheckConstraint("length(sha256) = 64", name="ck_attachments_sha256_length"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    evidence_id: Mapped[int] = mapped_column(ForeignKey("evidence.id", ondelete="CASCADE"))
    filename: Mapped[str] = mapped_column(String(255))
    storage_path: Mapped[str] = mapped_column(String(1024))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    content_type: Mapped[str | None] = mapped_column(String(255), nullable=True)
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    evidence: Mapped[Evidence] = relationship(back_populates="attachments")
    uploader: Mapped[User] = relationship(back_populates="uploaded_attachments", foreign_keys=[uploaded_by])


class Observation(Base):
    __tablename__ = "observations"
    __table_args__ = (
        UniqueConstraint("engagement_id", "ref_no", name="uq_observations_engagement_ref_no"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    engagement_id: Mapped[int] = mapped_column(ForeignKey("engagements.id", ondelete="CASCADE"))
    ref_no: Mapped[str] = mapped_column(String(30))
    criteria: Mapped[str] = mapped_column(Text)
    requirement_ref: Mapped[str] = mapped_column(String(100))
    requirement_text: Mapped[str] = mapped_column(Text)
    observation_text: Mapped[str] = mapped_column(Text)
    problem: Mapped[str] = mapped_column(Text)
    cause: Mapped[str] = mapped_column(Text)
    conclusion_category: Mapped[str | None] = mapped_column(String(30), nullable=True)
    severity: Mapped[str | None] = mapped_column(String(20), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    approved_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    withdraw_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    engagement: Mapped[Engagement] = relationship(back_populates="observations")
    creator: Mapped[User] = relationship(back_populates="created_observations", foreign_keys=[created_by])
    approver: Mapped[User | None] = relationship(
        back_populates="approved_observations", foreign_keys=[approved_by]
    )
    evidence: Mapped[list[Evidence]] = relationship(
        secondary=observation_evidence, back_populates="observations"
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    engagement_id: Mapped[int | None] = mapped_column(
        ForeignKey("engagements.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(100))
    object_type: Mapped[str] = mapped_column(String(100))
    object_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    user: Mapped[User] = relationship(back_populates="audit_logs")
    engagement: Mapped[Engagement | None] = relationship(back_populates="audit_logs")