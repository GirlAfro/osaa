import { apiRequest, apiRequestText } from "./client";

export type AuditEntry = {
  id: number; created_at: string; action: string; user_id: number; user_name: string;
  role: string; target_type: string | null; target_id: string | null; engagement_id: number | null;
  engagement_name: string | null; outcome: "SUCCESS" | "DENIED"; ip_address: string | null;
  details: Record<string, unknown>;
};
export type AuditQuery = { page?: number; page_size?: number; user_id?: number; action?: string; engagement_id?: number; outcome?: string; date_from?: string; date_to?: string };
export type AuditPage = { items: AuditEntry[]; page: number; page_size: number; total: number };

function query(params: AuditQuery) {
  const search = new URLSearchParams({ page: String(params.page ?? 1), page_size: String(params.page_size ?? 50) });
  Object.entries(params).forEach(([key, value]) => { if (key !== "page" && key !== "page_size" && value !== undefined && value !== "") search.set(key, String(value)); });
  return search.toString();
}
export const getSystemAudit = (params: AuditQuery = {}) => apiRequest<AuditPage>(`/api/audit?${query(params)}`);
export const exportSystemAudit = (params: AuditQuery = {}) => apiRequestText(`/api/audit/export.csv?${query({ ...params, page_size: 5000 })}`);
