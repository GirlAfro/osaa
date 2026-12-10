import { useEffect, useState } from "react";

import {
  exportSystemAudit,
  getSystemAudit,
  type AuditEntry,
  type AuditQuery,
} from "../api/audit";

const actions = [
  "login_success", "login_failed", "account_locked", "account_unlocked",
  "password_changed", "password_reset_by_admin", "create", "user_disabled_inactive",
  "engagement_create", "ai_consent_recorded", "scope_updated", "assignments_replaced",
  "member_add", "member_remove", "evidence_upload", "sanitisation_approve",
  "sanitisation_reject", "original_deleted", "conversation_created", "conversation_deleted",
  "chat_message", "chat_blocked", "finding_created", "finding_edited", "finding_submitted",
  "finding_returned", "finding_approved", "report_generated",
];

type FilterState = {
  user_id: string;
  action: string;
  engagement_id: string;
  outcome: string;
  date_from: string;
  date_to: string;
};

export function AuditPanel() {
  const [rows, setRows] = useState<AuditEntry[]>([]);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [filters, setFilters] = useState<FilterState>({
    user_id: "",
    action: "",
    engagement_id: "",
    outcome: "",
    date_from: "",
    date_to: "",
  });
  const pageSize = 50;

  function toQuery(): AuditQuery {
    return {
      page,
      page_size: pageSize,
      user_id: numericFilter(filters.user_id),
      action: filters.action,
      engagement_id: numericFilter(filters.engagement_id),
      outcome: filters.outcome,
      date_from: filters.date_from,
      date_to: filters.date_to,
    };
  }

  function load() {
    setLoading(true);
    setError("");
    getSystemAudit(toQuery())
      .then((result) => setRows(result.items))
      .catch(() => setError("Unable to load the system audit log."))
      .finally(() => setLoading(false));
  }

  useEffect(load, [page, filters]);

  async function exportCsv() {
    try {
      const csv = await exportSystemAudit(toQuery());
      const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = "system-audit.csv";
      link.click();
      URL.revokeObjectURL(url);
    } catch {
      setError("Unable to export the system audit log.");
    }
  }

  function update(key: keyof FilterState, value: string) {
    setPage(1);
    setFilters((current) => ({ ...current, [key]: value }));
  }

  return (
    <section className="panel">
      <div className="panel-heading">System audit</div>
      <div className="panel-body">
        <p>Activity of all users: sign-ins and actions in the system.</p>
        <div className="audit-filters">
          <label>User<input value={filters.user_id} inputMode="numeric" onChange={(e) => update("user_id", e.target.value)} placeholder="User id" /></label>
          <label>Action<select value={filters.action} onChange={(e) => update("action", e.target.value)}><option value="">All actions</option>{actions.map((action) => <option key={action} value={action}>{label(action)}</option>)}</select></label>
          <label>Engagement<input value={filters.engagement_id} inputMode="numeric" onChange={(e) => update("engagement_id", e.target.value)} placeholder="Engagement id" /></label>
          <label>Outcome<select value={filters.outcome} onChange={(e) => update("outcome", e.target.value)}><option value="">All outcomes</option><option value="SUCCESS">Success</option><option value="DENIED">Denied</option></select></label>
          <label>From<input type="date" value={filters.date_from} onChange={(e) => update("date_from", e.target.value)} /></label>
          <label>To<input type="date" value={filters.date_to} onChange={(e) => update("date_to", e.target.value)} /></label>
          <button className="btn btn-small" type="button" onClick={() => void exportCsv()}>Export CSV</button>
        </div>
        {loading ? <p>Loading audit log...</p> : error ? <div className="alert alert-danger">{error}</div> : rows.length === 0 ? <p>No audit entries match these filters.</p> : <AuditTable rows={rows} />}
        <div className="pagination"><button className="btn btn-small" type="button" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page}</span><button className="btn btn-small" type="button" disabled={rows.length < pageSize} onClick={() => setPage(page + 1)}>Next</button></div>
      </div>
    </section>
  );
}

function numericFilter(value: string): number | undefined {
  return value.trim() ? Number(value) : undefined;
}

function label(value: string): string {
  return value.replace(/_/g, " ").replace(/\b\w/g, (char: string) => char.toUpperCase());
}

function summary(row: AuditEntry): string {
  const details = row.details;
  if (row.action === "evidence_upload") return `Uploaded evidence '${String(details.file_name ?? "file")}'`;
  if (row.action === "sanitisation_approve") return `Approved sanitised evidence #${row.target_id}`;
  if (row.action === "sanitisation_reject") return `Rejected sanitised evidence #${row.target_id} (reason given)`;
  if (row.action === "chat_message") return "Sent a message to the AI assistant";
  if (row.action === "chat_blocked") return `Blocked: ${String(details.reason_code ?? "AI guard")}`;
  if (row.action === "finding_submitted") return `Submitted workpaper for ${String(details.requirement_id ?? row.target_id)}`;
  if (row.action === "password_changed") return "Changed password";
  return Object.entries(details).map(([key, value]) => `${label(key)}: ${String(value)}`).join(" · ") || label(row.action);
}

function AuditTable({ rows }: { rows: AuditEntry[] }) {
  return <table><thead><tr><th>Time</th><th>User</th><th>Role</th><th>Action</th><th>Summary</th><th>Engagement</th><th>Outcome</th></tr></thead><tbody>{rows.map((row) => <tr key={row.id} className={row.outcome === "DENIED" ? "audit-denied" : ""}><td>{new Date(row.created_at).toLocaleString()}</td><td>{row.user_name} (#{row.user_id})</td><td>{label(row.role)}</td><td title={row.action}>{label(row.action)}</td><td>{summary(row)}</td><td>{row.engagement_name ?? (row.engagement_id ? `#${row.engagement_id}` : "System")}</td><td><strong>{row.outcome}</strong></td></tr>)}</tbody></table>;
}
