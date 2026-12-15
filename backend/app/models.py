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
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    failed_login_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=utc_now)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    created_engagements: Mapped[list["Engagement"]] = relationship(
        back_populates="creator", foreign_keys="Engagement.created_by"
    )
    memberships: Mapped[list["EngagementMember"]] = relationship(back_populates="user")
    collected_evidence: Mapped[list["Evidence"]] = relationship(
        back_populates="collector", foreign_keys="Evidence.collected_by"
    )
    sanitisation_decisions: Mapped[list["Evidence"]] = relationship(
        back_populates="sanitisation_decider", foreign_keys="Evidence.sanitisation_decided_by"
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
    password_history: Mapped[list["PasswordHistory"]] = relationship(back_populates="user", cascade="all, delete-orphan")

    @property
    def is_locked(self) -> bool:
        if self.locked_until is None:
            return False
        locked_until = self.locked_until if self.locked_until.tzinfo else self.locked_until.replace(tzinfo=UTC)
        return locked_until > datetime.now(UTC)

    @validates("email")
    def normalize_email(self, key: str, value: str) -> str:
        return value.strip().lower()


class PasswordHistory(Base):
    __tablename__ = "password_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    user: Mapped[User] = relationship(back_populates="password_history")


class Criterion(Base):
    __tablename__ = "criteria"

    id: Mapped[int] = mapped_column(primary_key=True)
    standard_version: Mapped[str] = mapped_column(String(20), default="4.0.1")
    requirement_id: Mapped[str] = mapped_column(String(100))
    title: Mapped[str] = mapped_column(String(255))
    requirement_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    assessment_question: Mapped[str] = mapped_column(Text, default="")
    testing_procedures: Mapped[list[dict[str, str]] | None] = mapped_column(JSON, nullable=True)
    principal: Mapped[str | None] = mapped_column(String(20), nullable=True)
    principal_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    section: Mapped[str | None] = mapped_column(String(20), nullable=True)
    section_title: Mapped[str | None] = mapped_column(String(500), nullable=True)

    evidence: Mapped[list["Evidence"]] = relationship(back_populates="criterion")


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
    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    creator: Mapped[User] = relationship(back_populates="created_engagements", foreign_keys=[created_by])
    created_by_user: Mapped[User | None] = relationship(foreign_keys=[created_by_user_id])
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


class EngagementScope(Base):
    __tablename__ = "engagement_scope"
    __table_args__ = (UniqueConstraint("engagement_id", "criterion_id", name="uq_engagement_scope_engagement_criterion"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    engagement_id: Mapped[int] = mapped_column(ForeignKey("engagements.id", ondelete="CASCADE"))
    criterion_id: Mapped[int] = mapped_column(ForeignKey("criteria.id", ondelete="RESTRICT"))
    added_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class EngagementAssignment(Base):
    __tablename__ = "engagement_assignments"
    __table_args__ = (
        UniqueConstraint("engagement_id", "criterion_id", name="uq_engagement_assignments_engagement_criterion"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    engagement_id: Mapped[int] = mapped_column(ForeignKey("engagements.id", ondelete="CASCADE"))
    criterion_id: Mapped[int] = mapped_column(ForeignKey("criteria.id", ondelete="RESTRICT"))
    assessor_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    assigned_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class AIConsent(Base):
    __tablename__ = "ai_consent"

    id: Mapped[int] = mapped_column(primary_key=True)
    engagement_id: Mapped[int] = mapped_column(ForeignKey("engagements.id", ondelete="CASCADE"))
    consent_date: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    given_by_name: Mapped[str] = mapped_column(String(200))
    given_by_role: Mapped[str] = mapped_column(String(200))
    scope_of_ai_use: Mapped[str] = mapped_column(Text)
    withdrawn: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    recorded_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class AIAnalysis(Base):
    __tablename__ = "ai_analyses"

    id: Mapped[int] = mapped_column(primary_key=True)
    engagement_id: Mapped[int] = mapped_column(ForeignKey("engagements.id", ondelete="CASCADE"))
    criterion_id: Mapped[int] = mapped_column(ForeignKey("criteria.id", ondelete="RESTRICT"))
    evidence_ids: Mapped[list[int]] = mapped_column(JSON)
    input_hashes: Mapped[dict[str, str]] = mapped_column(JSON)
    provider: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(255))
    prompt_version: Mapped[str] = mapped_column(String(100))
    requested_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(20))
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    output_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    grounded_ratio: Mapped[float | None] = mapped_column(nullable=True)
    pan_masked_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class AIConversation(Base):
    __tablename__ = "ai_conversations"

    id: Mapped[int] = mapped_column(primary_key=True)
    engagement_id: Mapped[int] = mapped_column(ForeignKey("engagements.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    criterion_id: Mapped[int | None] = mapped_column(ForeignKey("criteria.id", ondelete="RESTRICT"), nullable=True)
    title: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    messages: Mapped[list["AIChatMessage"]] = relationship(back_populates="conversation", cascade="all, delete-orphan")


class AIChatMessage(Base):
    __tablename__ = "ai_chat_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    engagement_id: Mapped[int] = mapped_column(ForeignKey("engagements.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("ai_conversations.id", ondelete="CASCADE"), nullable=True)
    criterion_id: Mapped[int | None] = mapped_column(ForeignKey("criteria.id", ondelete="RESTRICT"), nullable=True)
    role: Mapped[str] = mapped_column(String(20))
    mode: Mapped[str] = mapped_column(String(30))
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20))
    prompt_version: Mapped[str] = mapped_column(String(100))
    model: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    conversation: Mapped[AIConversation | None] = relationship(back_populates="messages")


class Finding(Base):
    __tablename__ = "findings"

    id: Mapped[int] = mapped_column(primary_key=True)
    engagement_id: Mapped[int] = mapped_column(ForeignKey("engagements.id", ondelete="CASCADE"))
    criterion_id: Mapped[int] = mapped_column(ForeignKey("criteria.id", ondelete="RESTRICT"))
    result: Mapped[str | None] = mapped_column(String(30), nullable=True)
    narrative: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="DRAFT")
    text_source: Mapped[str] = mapped_column(String(30), default="MANUAL")
    source_analysis_id: Mapped[int | None] = mapped_column(
        ForeignKey("ai_analyses.id", ondelete="SET NULL"), nullable=True
    )
    source_chat_message_id: Mapped[int | None] = mapped_column(
        ForeignKey("ai_chat_messages.id", ondelete="SET NULL"), nullable=True
    )
    current_version: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    submitted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_comment: Mapped[str | None] = mapped_column(Text, nullable=True)


class FindingEvidence(Base):
    __tablename__ = "finding_evidence"

    finding_id: Mapped[int] = mapped_column(ForeignKey("findings.id", ondelete="CASCADE"), primary_key=True)
    evidence_id: Mapped[int] = mapped_column(ForeignKey("evidence.id", ondelete="RESTRICT"), primary_key=True)


class FindingVersion(Base):
    __tablename__ = "finding_versions"
    __table_args__ = (UniqueConstraint("finding_id", "version", name="uq_finding_versions_finding_version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    finding_id: Mapped[int] = mapped_column(ForeignKey("findings.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    result: Mapped[str | None] = mapped_column(String(30), nullable=True)
    narrative: Mapped[str] = mapped_column(Text)
    text_source: Mapped[str] = mapped_column(String(30))
    evidence_ids: Mapped[list[int]] = mapped_column(JSON)
    procedures: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    justification: Mapped[str | None] = mapped_column(Text, nullable=True)
    changed_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Evidence(Base):
    __tablename__ = "evidence"

    id: Mapped[int] = mapped_column(primary_key=True)
    engagement_id: Mapped[int] = mapped_column(ForeignKey("engagements.id", ondelete="CASCADE"))
    criterion_id: Mapped[int | None] = mapped_column(ForeignKey("criteria.id", ondelete="SET NULL"), nullable=True)
    storage_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content_type: Mapped[str | None] = mapped_column(String(255), nullable=True)
    type: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(255))
    source_person: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_role: Mapped[str | None] = mapped_column(String(255), nullable=True)
    doc_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    collected_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    status: Mapped[str] = mapped_column(String(40), default="UPLOADED")
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    manual_check_required: Mapped[bool] = mapped_column(Boolean, default=False)
    redacted_image_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    sanitisation_decided_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    sanitisation_decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    sanitisation_comment: Mapped[str | None] = mapped_column(Text, nullable=True)

    engagement: Mapped[Engagement] = relationship(back_populates="evidence")
    criterion: Mapped[Criterion | None] = relationship(back_populates="evidence")
    collector: Mapped[User] = relationship(back_populates="collected_evidence", foreign_keys=[collected_by])
    sanitisation_decider: Mapped[User | None] = relationship(
        back_populates="sanitisation_decisions", foreign_keys=[sanitisation_decided_by]
    )
    attachments: Mapped[list["Attachment"]] = relationship(
        back_populates="evidence", cascade="all, delete-orphan"
    )
    observations: Mapped[list["Observation"]] = relationship(
        secondary=observation_evidence, back_populates="evidence"
    )
    pages: Mapped[list["EvidencePage"]] = relationship(
        back_populates="evidence", cascade="all, delete-orphan"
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


class EvidencePage(Base):
    __tablename__ = "evidence_pages"
    __table_args__ = (UniqueConstraint("evidence_id", "page_number", name="uq_evidence_pages_evidence_page"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    evidence_id: Mapped[int] = mapped_column(ForeignKey("evidence.id", ondelete="CASCADE"))
    page_number: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text, default="")
    method: Mapped[str] = mapped_column(String(30))
    ocr_confidence: Mapped[float | None] = mapped_column(nullable=True)

    evidence: Mapped[Evidence] = relationship(back_populates="pages")
    boxes: Mapped[list["EvidencePageWord"]] = relationship(
        back_populates="page", cascade="all, delete-orphan"
    )
    detections: Mapped[list["PanDetection"]] = relationship(
        back_populates="page", cascade="all, delete-orphan"
    )


class EvidencePageWord(Base):
    __tablename__ = "evidence_page_words"

    id: Mapped[int] = mapped_column(primary_key=True)
    page_id: Mapped[int] = mapped_column(ForeignKey("evidence_pages.id", ondelete="CASCADE"))
    text: Mapped[str] = mapped_column(String(255))
    x: Mapped[int] = mapped_column(Integer)
    y: Mapped[int] = mapped_column(Integer)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)

    page: Mapped[EvidencePage] = relationship(back_populates="boxes")


class PanDetection(Base):
    __tablename__ = "pan_detections"

    id: Mapped[int] = mapped_column(primary_key=True)
    page_id: Mapped[int] = mapped_column(ForeignKey("evidence_pages.id", ondelete="CASCADE"))
    count: Mapped[int] = mapped_column(Integer, default=0)
    method: Mapped[str] = mapped_column(String(30))
    ocr_confidence: Mapped[float | None] = mapped_column(nullable=True)

    page: Mapped[EvidencePage] = relationship(back_populates="detections")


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
    actor_role: Mapped[str | None] = mapped_column(String(30), nullable=True)
    target_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(20), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    user: Mapped[User] = relationship(back_populates="audit_logs")
    engagement: Mapped[Engagement | None] = relationship(back_populates="audit_logs")
