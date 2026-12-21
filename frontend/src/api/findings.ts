import { apiRequest } from "./client";

export type FindingResult = "IN_PLACE" | "NOT_IN_PLACE" | "NOT_APPLICABLE" | "NOT_TESTED";
export type FindingStatus = "DRAFT" | "SUBMITTED" | "RETURNED" | "APPROVED";
export type Procedure = { procedure_ref: string; response: string; evidence_ids: number[] };
export type Finding = {
  id: number;
  engagement_id: number;
  criterion_id: number;
  result: FindingResult | null;
  narrative: string;
  status: FindingStatus;
  text_source: string;
  source_chat_message_id: number | null;
  current_version: number;
  created_by: number;
  created_at: string;
  updated_at: string;
  submitted_by: number | null;
  submitted_at: string | null;
  reviewed_by: number | null;
  reviewed_at: string | null;
  review_comment: string | null;
  evidence_ids: number[];
  procedures: Procedure[] | null;
  notes: string | null;
  justification: string | null;
};
export type FindingVersion = {
  id: number;
  finding_id: number;
  version: number;
  result: FindingResult | null;
  narrative: string;
  text_source: string;
  evidence_ids: number[];
  procedures: Procedure[] | null;
  notes: string | null;
  justification: string | null;
  changed_by: number;
  changed_at: string;
};
export type FindingPatch = {
  source_chat_message_id?: number;
  result?: FindingResult;
  narrative?: string;
  evidence_ids?: number[];
  procedures?: Procedure[];
  notes?: string;
  justification?: string;
};

const findingStatusPriority: Record<FindingStatus, number> = {
  DRAFT: 1,
  RETURNED: 2,
  SUBMITTED: 3,
  APPROVED: 4,
};

export const selectCurrentFinding = (findings: Finding[], criterionId: number): Finding | undefined =>
  findings
    .filter((item) => item.criterion_id === criterionId)
    .sort(
      (left, right) =>
        findingStatusPriority[right.status] - findingStatusPriority[left.status] ||
        Date.parse(right.updated_at) - Date.parse(left.updated_at) ||
        right.id - left.id,
    )[0];

export const getFindings = (id: number) => apiRequest<Finding[]>(`/api/engagements/${id}/findings`);
export type FindingCreate = {
  source_chat_message_id?: number;
  result?: FindingResult;
  narrative?: string;
  evidence_ids?: number[];
  procedures?: Procedure[];
  notes?: string;
  justification?: string;
};
export const createFinding = (id: number, criterionId: number, body: FindingCreate = {}) =>
  apiRequest<Finding>(`/api/engagements/${id}/findings`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ criterion_id: criterionId, ...body }),
  });
export const editFinding = (id: number, findingId: number, body: FindingPatch) =>
  apiRequest<Finding>(`/api/engagements/${id}/findings/${findingId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
export const submitFinding = (id: number, findingId: number) =>
  apiRequest<Finding>(`/api/engagements/${id}/findings/${findingId}/submit`, { method: "POST" });
export const approveFinding = (id: number, findingId: number) =>
  apiRequest<Finding>(`/api/engagements/${id}/findings/${findingId}/approve`, { method: "POST" });
export const returnFinding = (id: number, findingId: number, comment: string) =>
  apiRequest<Finding>(`/api/engagements/${id}/findings/${findingId}/return`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ comment }),
  });
export const reopenFinding = (id: number, findingId: number, comment: string) =>
  apiRequest<Finding>(`/api/engagements/${id}/findings/${findingId}/reopen`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ comment }),
  });
export const getFindingVersions = (id: number, findingId: number) =>
  apiRequest<FindingVersion[]>(`/api/engagements/${id}/findings/${findingId}/versions`);
