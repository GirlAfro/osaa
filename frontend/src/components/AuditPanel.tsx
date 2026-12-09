import { useEffect, useState } from "react";
import { getSystemAudit, type AuditEntry } from "../api/audit";

export function AuditPanel() {
  const [rows, setRows] = useState<AuditEntry[]>([]);
  const [page, setPage] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const limit = 50;
  useEffect(() => {
    setLoading(true);
    setError("");
    getSystemAudit({ limit, offset: page * limit })
      .then(setRows)
      .catch((e) => setError(e instanceof Error ? e.message : "Unable to load audit log"))
      .finally(() => setLoading(false));
  }, [page]);
  return (
    <section className="panel">
      <div className="panel-heading">System audit</div>
      <div className="panel-body">
        {loading ? (
          <p>Loading audit log...</p>
        ) : error ? (
          <div className="alert alert-danger">{error}</div>
        ) : rows.length === 0 ? (
          <p>No audit entries are available.</p>
        ) : (
          <>
            <table>
              <thead>
                <tr>
                  <th>Time</th>
                  <th>User</th>
                  <th>Action</th>
                  <th>Summary</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.id}>
                    <td>{new Date(row.created_at).toLocaleString()}</td>
                    <td>{row.user_name}</td>
                    <td>{row.action}</td>
                    <td>{summary(row.details)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="pagination">
              <button
                className="btn btn-small"
                type="button"
                disabled={page === 0}
                onClick={() => setPage(page - 1)}
              >
                Previous
              </button>
              <span>Page {page + 1}</span>
              <button
                className="btn btn-small"
                type="button"
                disabled={rows.length < limit}
                onClick={() => setPage(page + 1)}
              >
                Next
              </button>
            </div>
          </>
        )}
      </div>
    </section>
  );
}

function summary(details: Record<string, unknown>) {
  const values = Object.entries(details)
    .filter(([key]) => key !== "engagement_id")
    .map(([key, value]) => `${key}: ${Array.isArray(value) ? value.join(", ") : String(value)}`);
  return values.join(" · ") || "No additional details";
}
