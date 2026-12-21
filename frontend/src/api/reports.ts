import { apiRequest, apiRequestText } from "./client";

export type Report = {
  engagement: {
    name: string;
    lead: string | null;
    creator: { name: string } | null;
    generated_at: string;
    generated_by: { name: string } | null;
  };
  overall_result: string;
  assessment_type: string;
  completion_status: string;
  counts: Record<string, number>;
  warnings: string[];
  summary_by_requirement: Array<Record<string, string | number>>;
  findings: Array<{
    criterion: { code: string; text: string | null };
    result: string;
    narrative: string;
    procedures: Array<{ procedure_ref: string; response: string; evidence_references: string[] }>;
    justification: string | null;
    assessor: { name: string } | null;
    approved_by: { name: string } | null;
    approved_at: string | null;
    approved_version: number;
    version: number;
    text_source: string;
    evidence: Array<{ reference: string }>;
  }>;
  not_applicable: Array<{ criterion: { code: string }; justification: string | null }>;
  open_requirements: Array<{
    criterion: { code: string; text: string | null };
    status: string | null;
    assignee: { name: string } | null;
  }>;
  open_requirement_count: number;
  evidence_register: Array<{
    reference: string;
    file_name: string;
    type: string;
    original_sha256: string | null;
    sanitisation_approved_by: { name: string } | null;
    sanitisation_approved_at: string | null;
    criteria: string[];
    procedures: string[];
    eligible: boolean;
  }>;
  ai_use: {
    consent_active: boolean;
    approved_ai_finding_count: number;
    sources: Array<{ provider: string; model: string | null; prompt_version: string | null }>;
    disclosure: string;
    label: string;
  };
};

export const getReport = (id: number) => apiRequest<Report>(`/api/engagements/${id}/report`);
export const getPrintableReport = (id: number) =>
  apiRequestText(`/api/engagements/${id}/report.html`);
