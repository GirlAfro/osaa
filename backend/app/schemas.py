from datetime import date, datetime
from typing import Annotated, Literal

from email_validator import EmailNotValidError, validate_email
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator
from app.config import settings

SystemRole = Literal["admin", "lead_assessor", "assessor"]
EngagementRole = Literal["lead", "assessor"]
EngagementStatus = Literal["planned", "active", "closed"]
EvidenceType = Literal["interview", "document", "record", "observation"]
ConclusionCategory = Literal["existence", "compliance", "effectiveness", "economy", "efficiency"]
Severity = Literal["major", "minor"]
ObservationStatus = Literal["draft", "checked", "approved", "locked", "withdrawn"]


def validate_email_address(value: str) -> str:
    try:
        local_part, separator, domain = value.rpartition("@")
        if not separator:
            raise ValueError("Invalid email address")
        reserved_suffix = next(
            (suffix for suffix in (".local", ".test") if domain.lower().endswith(suffix)),
            None,
        )
        if reserved_suffix is not None:
            validation_domain = f"{domain[:-len(reserved_suffix)]}.example"
            normalized = validate_email(
                f"{local_part}@{validation_domain}",
                check_deliverability=False,
            ).normalized
            return f"{normalized.rsplit('@', 1)[0]}@{domain.lower()}"
        return validate_email(value, check_deliverability=False).normalized
    except EmailNotValidError as error:
        raise ValueError("Invalid email address") from error


EmailAddress = Annotated[str, AfterValidator(validate_email_address)]


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ResponseModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class UserCreate(RequestModel):
    email: EmailAddress
    full_name: str = Field(min_length=1, max_length=200)
    role: SystemRole = "assessor"

    @field_validator("email", mode="before")
    @classmethod
    def lowercase_email(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value

class UserPatch(RequestModel):
    role: SystemRole | None = None
    is_active: bool | None = None


class UserOut(ResponseModel):
    id: int
    email: EmailAddress
    full_name: str
    role: SystemRole
    is_active: bool
    created_at: datetime
    is_locked: bool
    must_change_password: bool
    last_login_at: datetime | None


class UserOneTimeOut(UserOut):
    one_time_password: str


class UserLookupOut(ResponseModel):
    id: int
    full_name: str
    email: EmailAddress
    role: SystemRole


class Token(ResponseModel):
    access_token: str
    token_type: str = "bearer"
    must_change_password: bool = False


class ChangePasswordRequest(RequestModel):
    current_password: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, value: str) -> str:
        if len(value) < settings.password_min_length or not any(char.isalpha() for char in value) or not any(char.isdigit() for char in value):
            raise ValueError(f"Password must be at least {settings.password_min_length} characters and contain a letter and a digit")
        return value


class EngagementCreate(RequestModel):
    lead_user_id: int | None = None
    client_name: str = Field(min_length=1, max_length=255)
    location: str = Field(min_length=1, max_length=255)
    purpose: str
    scope: str
    start_date: date
    end_date: date
    ai_consent: bool = False


class EngagementUpdate(RequestModel):
    client_name: str | None = Field(default=None, min_length=1, max_length=255)
    location: str | None = Field(default=None, min_length=1, max_length=255)
    purpose: str | None = None
    scope: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    ai_consent: bool | None = None
    status: EngagementStatus | None = None


class EngagementPatch(RequestModel):
    scope: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    ai_consent: bool | None = None
    status: EngagementStatus | None = None


class EngagementOut(ResponseModel):
    id: int
    client_name: str
    location: str
    purpose: str
    scope: str
    start_date: date
    end_date: date
    ai_consent: bool
    ai_consent_date: datetime | None
    status: EngagementStatus
    created_by: int
    created_by_user_id: int | None
    created_by_name: str | None
    created_at: datetime
    my_role: EngagementRole | None = None


class EngagementCreateConfirmation(ResponseModel):
    id: int
    name: str
    lead_user_id: int
    lead_name: str


class CriterionOut(ResponseModel):
    id: int
    standard_version: str
    requirement_id: str
    title: str
    requirement_text: str | None
    assessment_question: str
    testing_procedures: list[dict[str, str]] | None
    principal: str | None
    principal_title: str | None
    section: str | None
    section_title: str | None


class MemberAdd(RequestModel):
    user_id: int
    role: EngagementRole


class MemberRolePatch(RequestModel):
    engagement_role: EngagementRole


class EngagementScopeUpdate(RequestModel):
    criterion_ids: list[int] = Field(default_factory=list)


class AIConsentCreate(RequestModel):
    consent_date: datetime
    given_by_name: str = Field(min_length=1, max_length=200)
    given_by_role: str = Field(min_length=1, max_length=200)
    scope_of_ai_use: str = Field(min_length=1)
    withdrawn: bool = False

    @field_validator("given_by_name", "given_by_role", mode="before")
    @classmethod
    def strip_consent_identity(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class AIConsentOut(ResponseModel):
    id: int
    engagement_id: int
    consent_date: datetime
    given_by_name: str
    given_by_role: str
    scope_of_ai_use: str
    withdrawn: bool
    recorded_by: int
    recorded_at: datetime


class AIAnalysisCreate(RequestModel):
    criterion_id: int
    evidence_ids: list[int] = Field(min_length=1)


class AIAnalysisOut(ResponseModel):
    id: int
    engagement_id: int
    criterion_id: int
    evidence_ids: list[int]
    input_hashes: dict[str, str]
    provider: str
    model: str
    prompt_version: str
    requested_by: int
    requested_at: datetime
    completed_at: datetime | None
    status: str
    failure_reason: str | None
    output_json: dict | None
    grounded_ratio: float | None
    pan_masked_count: int
    label: str = "AI-generated suggestion - requires assessor review"


class AIAnalysisExcerpt(RequestModel):
    evidence_id: int
    quote: str
    grounded: bool | None = None


class AIAnalysisObservation(RequestModel):
    text: str
    excerpts: list[AIAnalysisExcerpt] = Field(default_factory=list)


class AIAnalysisResult(RequestModel):
    observations: list[AIAnalysisObservation]
    gaps: list[str]
    indicative_assessment: Literal[
        "In Place",
        "Not in Place",
        "Not Applicable",
        "Not Tested",
        "Insufficient evidence",
    ]
    rationale: str


ChatMode = Literal["chat", "draft_workpaper"]


class ChatCreate(RequestModel):
    message: str = Field(min_length=1, max_length=4000)
    mode: ChatMode = "chat"
    criterion_id: int | None = None
    notes: str | None = Field(default=None, max_length=8000)
    conversation_id: int | None = None
    evidence_ids: list[int] | None = None

    @field_validator("message", "notes", mode="before")
    @classmethod
    def reject_blank_chat_text(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            raise ValueError("Text must not be blank")
        return value


class ChatMessageOut(ResponseModel):
    id: int
    engagement_id: int
    user_id: int
    conversation_id: int | None
    criterion_id: int | None
    role: Literal["user", "assistant"]
    mode: ChatMode
    content: str
    status: Literal["OK", "BLOCKED", "FAILED"]
    prompt_version: str
    model: str
    created_at: datetime


class DraftProcedureOut(RequestModel):
    procedure_ref: str
    response: str
    evidence_ids: list[int]


class DraftWorkpaperOut(RequestModel):
    procedures: list[DraftProcedureOut]
    narrative: str = ""
    suggested_result: Literal["IN_PLACE", "NOT_IN_PLACE", "NOT_APPLICABLE", "NOT_TESTED"]
    justification: str
    gaps: list[str]


class ChatResponse(ResponseModel):
    message_id: int
    conversation_id: int
    answer: str | None = None
    draft: DraftWorkpaperOut | None = None
    cited_evidence_ids: list[int] = Field(default_factory=list)
    invalid_citations: list[int] = Field(default_factory=list)
    truncated: bool = False
    status: Literal["OK"] = "OK"


class ConversationOut(ResponseModel):
    id: int
    engagement_id: int
    user_id: int
    criterion_id: int | None
    title: str
    created_at: datetime
    updated_at: datetime


FindingResult = Literal["IN_PLACE", "NOT_IN_PLACE", "NOT_APPLICABLE", "NOT_TESTED"]
FindingStatus = Literal["DRAFT", "SUBMITTED", "APPROVED", "RETURNED"]
FindingTextSource = Literal["MANUAL", "AI_SUGGESTION", "AI_SUGGESTION_EDITED"]


class ProcedureEntry(RequestModel):
    procedure_ref: str
    response: str
    evidence_ids: list[int] = Field(default_factory=list)


class FindingCreate(RequestModel):
    criterion_id: int
    source_analysis_id: int | None = None
    source_chat_message_id: int | None = None
    result: FindingResult | None = None
    narrative: str | None = None
    evidence_ids: list[int] | None = None
    procedures: list[ProcedureEntry] | None = None
    notes: str | None = None
    justification: str | None = None


class FindingPatch(RequestModel):
    source_chat_message_id: int | None = None
    result: FindingResult | None = None
    narrative: str | None = None
    evidence_ids: list[int] | None = None
    procedures: list[ProcedureEntry] | None = None
    notes: str | None = None
    justification: str | None = None


class FindingReviewRequest(RequestModel):
    comment: str


class FindingOut(ResponseModel):
    id: int
    engagement_id: int
    criterion_id: int
    result: FindingResult | None
    narrative: str
    status: FindingStatus
    text_source: FindingTextSource
    source_analysis_id: int | None
    source_chat_message_id: int | None
    current_version: int
    created_by: int
    created_at: datetime
    updated_at: datetime
    submitted_by: int | None
    submitted_at: datetime | None
    reviewed_by: int | None
    reviewed_at: datetime | None
    review_comment: str | None
    evidence_ids: list[int]
    procedures: list[ProcedureEntry] | None
    notes: str | None
    justification: str | None


class FindingVersionOut(ResponseModel):
    id: int
    finding_id: int
    version: int
    result: FindingResult | None
    narrative: str
    text_source: FindingTextSource
    evidence_ids: list[int]
    procedures: list[ProcedureEntry] | None
    notes: str | None
    justification: str | None
    changed_by: int
    changed_at: datetime


class MemberOut(ResponseModel):
    id: int
    engagement_id: int
    user_id: int
    role: EngagementRole


class MemberDetailOut(MemberOut):
    full_name: str
    email: EmailAddress


class AssignmentCreate(RequestModel):
    criterion_id: int
    assessor_user_id: int


class AssignmentOut(ResponseModel):
    criterion_id: int
    requirement_id: str
    title: str
    assessor_user_id: int
    assessor_name: str


class MyWorkpaperOut(ResponseModel):
    criterion_id: int
    requirement_id: str
    title: str
    assessor_user_id: int
    status: str


class AttachmentOut(ResponseModel):
    id: int
    evidence_id: int
    filename: str
    sha256: str
    size_bytes: int
    content_type: str | None
    uploaded_by: int
    uploaded_at: datetime


class EvidencePageWordOut(ResponseModel):
    id: int
    page_id: int
    text: str
    x: int
    y: int
    width: int
    height: int


class EvidencePageOut(ResponseModel):
    id: int
    evidence_id: int
    page_number: int
    text: str
    method: str
    ocr_confidence: float | None
    boxes: list[EvidencePageWordOut] = Field(default_factory=list)


class PanDetectionOut(ResponseModel):
    id: int
    page_id: int
    count: int
    method: str
    ocr_confidence: float | None


class EvidenceCreate(RequestModel):
    type: EvidenceType
    title: str = Field(min_length=1, max_length=255)
    source_person: str | None = None
    source_role: str | None = None
    doc_reference: str | None = None
    collected_at: datetime
    notes: str | None = None


class EvidenceOut(ResponseModel):
    id: int
    engagement_id: int
    criterion_id: int | None
    sha256: str | None
    size_bytes: int | None
    content_type: str | None
    type: EvidenceType
    title: str
    source_person: str | None
    source_role: str | None
    doc_reference: str | None
    collected_at: datetime
    collected_by: int
    collected_by_name: str | None = None
    notes: str | None
    created_at: datetime
    status: str
    failure_reason: str | None = None
    manual_check_required: bool
    redacted_image_link: str | None = None
    sanitisation_decided_by: int | None = None
    sanitisation_decided_by_name: str | None = None
    sanitisation_decided_at: datetime | None = None
    sanitisation_comment: str | None = None
    attachments: list[AttachmentOut] = Field(default_factory=list)
    pages: list[EvidencePageOut] = Field(default_factory=list)


class ObservationCreate(RequestModel):
    ref_no: str = Field(min_length=1, max_length=30)
    criteria: str
    requirement_ref: str
    requirement_text: str
    observation_text: str
    problem: str
    cause: str
    conclusion_category: ConclusionCategory | None = None
    severity: Severity | None = None
    evidence_ids: list[int] = Field(default_factory=list)


class ObservationUpdate(RequestModel):
    ref_no: str | None = Field(default=None, min_length=1, max_length=30)
    criteria: str | None = None
    requirement_ref: str | None = None
    requirement_text: str | None = None
    observation_text: str | None = None
    problem: str | None = None
    cause: str | None = None
    conclusion_category: ConclusionCategory | None = None
    severity: Severity | None = None
    evidence_ids: list[int] | None = None


class ObservationOut(ResponseModel):
    id: int
    engagement_id: int
    ref_no: str
    criteria: str
    requirement_ref: str
    requirement_text: str
    observation_text: str
    problem: str
    cause: str
    conclusion_category: ConclusionCategory | None
    severity: Severity | None
    status: ObservationStatus
    created_by: int
    approved_by: int | None
    approved_at: datetime | None
    locked_at: datetime | None
    withdraw_reason: str | None
    created_at: datetime
    updated_at: datetime
    evidence: list[EvidenceOut] = Field(default_factory=list)


class SanitiseTextRequest(RequestModel):
    text: str = Field(min_length=1, max_length=20000)

    @field_validator("text")
    @classmethod
    def reject_blank_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Text must not be empty")
        return stripped


class SanitiseTextResponse(ResponseModel):
    sanitised_text: str
    candidate_count: int
    warnings: list[str] = Field(default_factory=list)
    detector_version: str


class SanitisationApprovalRequest(RequestModel):
    manual_check_confirmed: bool = False


class SanitisationRejectRequest(RequestModel):
    comment: str = Field(min_length=1, max_length=2000)

    @field_validator("comment")
    @classmethod
    def reject_blank_comment(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Comment must not be blank")
        return stripped


class SanitisationOut(ResponseModel):
    evidence_id: int
    status: str
    sanitised_text: str
    detection_counts: dict[int, int]
    manual_check_required: bool
    redacted_image_link: str | None
    collected_by: int
    collected_by_name: str
    sanitisation_decided_by: int | None = None
    sanitisation_decided_by_name: str | None = None
    sanitisation_decided_at: datetime | None = None
    sanitisation_comment: str | None = None


class AuditLogOut(ResponseModel):
    id: int
    user_id: int
    engagement_id: int | None
    action: str
    object_type: str
    object_id: str | None
    details: dict[str, object]
    timestamp: datetime
