import { apiRequest } from "./client";

export type AuditEntry = {
  id: number;
  created_at: string;
  action: string;
  user_id: number;
  user_name: string;
  details: Record<string, unknown>;
};
export type AuditQuery = { limit?: number; offset?: number; action?: string };

function query(params: AuditQuery) {
  const search = new URLSearchParams({
    limit: String(params.limit ?? 50),
    offset: String(params.offset ?? 0),
  });
  if (params.action) search.set("action", params.action);
  return search.toString();
}
export const getSystemAudit = (params: AuditQuery = {}) =>
  apiRequest<AuditEntry[]>(`/api/audit?${query(params)}`);
