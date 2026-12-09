import { apiRequest } from "./client";

export type EvidencePage = {
  id: number;
  evidence_id: number;
  page_number: number;
  text: string;
  method: string;
  ocr_confidence: number | null;
  boxes: Array<{
    id: number;
    page_id: number;
    text: string;
    x: number;
    y: number;
    width: number;
    height: number;
  }>;
};
export type Evidence = {
  id: number;
  engagement_id: number;
  criterion_id: number | null;
  sha256: string | null;
  size_bytes: number | null;
  content_type: string | null;
  type: string;
  title: string;
  collected_at: string;
  collected_by: number;
  collected_by_name: string | null;
  created_at: string;
  status: string;
  failure_reason: string | null;
  manual_check_required: boolean;
  sanitisation_decided_by: number | null;
  sanitisation_decided_by_name: string | null;
  sanitisation_decided_at: string | null;
  sanitisation_comment: string | null;
  pages: EvidencePage[];
};
export type Sanitisation = {
  evidence_id: number;
  status: string;
  sanitised_text: string;
  detection_counts: Record<string, number>;
  manual_check_required: boolean;
  redacted_image_link: string | null;
  collected_by: number;
  collected_by_name: string;
  sanitisation_decided_by: number | null;
  sanitisation_decided_by_name: string | null;
  sanitisation_decided_at: string | null;
  sanitisation_comment: string | null;
};

export const getEvidence = (id: number) =>
  apiRequest<Evidence[]>(`/api/engagements/${id}/evidence`);
export const getEvidenceDetail = (id: number, evidenceId: number) =>
  apiRequest<Evidence>(`/api/engagements/${id}/evidence/${evidenceId}`);
export const getSanitisation = (id: number, evidenceId: number) =>
  apiRequest<Sanitisation>(`/api/engagements/${id}/evidence/${evidenceId}/sanitisation`);

export function uploadEvidence(id: number, file: File, criterionId?: number): Promise<Evidence> {
  const body = new FormData();
  body.append("file", file);
  if (criterionId) body.append("criterion_id", String(criterionId));
  return apiRequest<Evidence>(`/api/engagements/${id}/evidence`, { method: "POST", body });
}

export const approveSanitisation = (
  id: number,
  evidenceId: number,
  manualCheckConfirmed: boolean,
) =>
  apiRequest<Sanitisation>(`/api/engagements/${id}/evidence/${evidenceId}/sanitisation/approve`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ manual_check_confirmed: manualCheckConfirmed }),
  });
export const rejectSanitisation = (id: number, evidenceId: number, comment: string) =>
  apiRequest<Sanitisation>(`/api/engagements/${id}/evidence/${evidenceId}/sanitisation/reject`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ comment }),
  });
