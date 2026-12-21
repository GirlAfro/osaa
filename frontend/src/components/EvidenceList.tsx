import { useEffect, useMemo, useState } from "react";

import type { Criterion, Member } from "../api/engagements";
import type { Evidence, Sanitisation } from "../api/evidence";

const labels: Record<string, string> = {
  UPLOADED: "Uploaded",
  SANITISATION_APPROVED: "Approved",
  SANITISATION_REJECTED: "Rejected",
  FAILED: "Failed",
};
const statusOptions = [
  ["SANITISATION_PENDING", "Pending sanitisation"],
  ["SANITISATION_APPROVED", "Approved"],
  ["SANITISATION_REJECTED", "Rejected"],
  ["UPLOADED", "Uploaded"],
  ["FAILED", "Failed"],
] as const;
function counts(item: Sanitisation | undefined) {
  return Object.values(item?.detection_counts ?? {}).reduce((total, value) => total + value, 0);
}
function ocrUsed(item: Evidence) {
  return item.pages.some((page) => page.method === "ocr");
}
function rejection(item: Evidence, members: Member[]) {
  if (item.status !== "SANITISATION_REJECTED") return null;
  const name =
    item.sanitisation_decided_by_name ??
    members.find((member) => member.user_id === item.sanitisation_decided_by)?.full_name ??
    `User #${item.sanitisation_decided_by ?? "unknown"}`;
  return `Rejected by ${name} on ${item.sanitisation_decided_at ? new Date(item.sanitisation_decided_at).toLocaleString() : "unknown date"}: ${item.sanitisation_comment ?? "No reason provided."}`;
}
function status(item: Evidence, currentUserId: number) {
  if (item.status === "SANITISATION_PENDING")
    return item.collected_by === currentUserId
      ? "Awaiting your review"
      : `Awaiting review by ${item.collected_by_name ?? "uploader"}`;
  if (item.status === "SANITISATION_APPROVED")
    return `Approved by ${item.sanitisation_decided_by_name ?? "reviewer"}`;
  if (item.status === "SANITISATION_REJECTED")
    return `Rejected by ${item.sanitisation_decided_by_name ?? "reviewer"}: ${item.sanitisation_comment ?? "No reason provided."}`;
  return labels[item.status] ?? item.status;
}

export function EvidenceList({
  engagementId,
  items,
  sanitisation,
  criteria,
  members,
  currentUserId,
  selectedId,
  onSelect,
}: {
  engagementId: number;
  items: Evidence[];
  sanitisation: Record<number, Sanitisation>;
  criteria: Criterion[];
  members: Member[];
  currentUserId: number;
  selectedId: number | null;
  onSelect: (id: number) => void;
}) {
  const [query, setQuery] = useState("");
  const [criterionId, setCriterionId] = useState("");
  const [myUploads, setMyUploads] = useState(false);
  const [statusFilter, setStatusFilter] = useState("");
  useEffect(() => {
    setQuery("");
    setCriterionId("");
    setMyUploads(false);
    setStatusFilter("");
  }, [engagementId]);
  const filteredItems = useMemo(() => {
    const text = query.trim().toLowerCase();
    return items.filter((item) => {
      const criterion = criteria.find((entry) => entry.id === item.criterion_id);
      const searchable = [
        item.title,
        String(item.id),
        `e${item.id}`,
        criterion?.requirement_id ?? "",
        criterion?.title ?? "",
      ].join(" ").toLowerCase();
      return (
        (!text || searchable.includes(text)) &&
        (!criterionId ||
          (criterionId === "unassigned" ? item.criterion_id == null : String(item.criterion_id) === criterionId)) &&
        (!myUploads || item.collected_by === currentUserId) &&
        (!statusFilter || item.status === statusFilter)
      );
    });
  }, [criteria, currentUserId, criterionId, items, myUploads, query, statusFilter]);
  const clearFilters = () => {
    setQuery("");
    setCriterionId("");
    setMyUploads(false);
    setStatusFilter("");
  };
  return (
    <section className="panel">
      <div className="panel-heading">Evidence</div>
      <div className="panel-body evidence-table">
        <div className="evidence-filters form-grid">
          <label htmlFor="evidence-search">
            Search by filename, evidence ID or requirement
            <input
              id="evidence-search"
              placeholder="Search by filename, evidence ID or requirement"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
          <label htmlFor="evidence-requirement">
            Requirement
            <select
              id="evidence-requirement"
              value={criterionId}
              onChange={(event) => setCriterionId(event.target.value)}
            >
              <option value="">All requirements</option>
              {criteria.map((criterion) => (
                <option key={criterion.id} value={criterion.id}>
                  {criterion.requirement_id} — {criterion.title}
                </option>
              ))}
              <option value="unassigned">Unassigned evidence</option>
            </select>
          </label>
          <label htmlFor="evidence-status">
            Status
            <select
              id="evidence-status"
              value={statusFilter}
              onChange={(event) => setStatusFilter(event.target.value)}
            >
              <option value="">All statuses</option>
              {statusOptions.map(([value, name]) => (
                <option key={value} value={value}>{name}</option>
              ))}
            </select>
          </label>
          <label className="check-row" htmlFor="evidence-my-uploads">
            <input
              id="evidence-my-uploads"
              type="checkbox"
              checked={myUploads}
              onChange={(event) => setMyUploads(event.target.checked)}
            />
            My uploads
          </label>
          <button className="btn btn-small" type="button" onClick={clearFilters}>
            Clear filters
          </button>
        </div>
        <p className="form-hint">
          Showing {filteredItems.length} of {items.length} evidence items
        </p>
        {items.length === 0 ? (
          <p>No evidence has been uploaded.</p>
        ) : filteredItems.length === 0 ? (
          <p>No evidence matches the selected filters.</p>
        ) : (
        <table>
          <thead>
            <tr>
              <th>File</th>
              <th>Type</th>
              <th>Size</th>
              <th>Uploader</th>
              <th>Uploaded</th>
              <th>SHA-256</th>
              <th>Status</th>
              <th>OCR</th>
              <th>Detected / masked</th>
            </tr>
          </thead>
          <tbody>
            {filteredItems.map((item) => (
              <tr key={item.id} className={selectedId === item.id ? "selected-row" : ""}>
                <td>
                  <button className="link-button" type="button" onClick={() => onSelect(item.id)}>
                    {item.title}
                  </button>
                  {item.status === "SANITISATION_PENDING" && (
                    <button
                      className="btn btn-small review-now"
                      type="button"
                      onClick={() => onSelect(item.id)}
                    >
                      {item.collected_by === currentUserId ? "Review now" : "View sanitised text"}
                    </button>
                  )}
                </td>
                <td>{item.type}</td>
                <td>
                  {item.size_bytes == null ? "—" : `${(item.size_bytes / 1024).toFixed(1)} KB`}
                </td>
                <td>
                  {item.collected_by_name ??
                    members.find((member) => member.user_id === item.collected_by)?.full_name ??
                    `User #${item.collected_by}`}
                </td>
                <td>{new Date(item.created_at).toLocaleString()}</td>
                <td className="hash">{item.sha256 ?? "—"}</td>
                <td>
                  <span className={`status status-${item.status.toLowerCase()}`}
                    title={rejection(item, members) ?? undefined}>
                    {status(item, currentUserId)}
                  </span>
                </td>
                <td>{ocrUsed(item) ? "Yes" : "No"}</td>
                <td>
                  {counts(sanitisation[item.id])} / {counts(sanitisation[item.id])}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        )}
      </div>
    </section>
  );
}
