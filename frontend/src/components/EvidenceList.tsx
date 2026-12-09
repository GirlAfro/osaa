import type { Member } from "../api/engagements";
import type { Evidence, Sanitisation } from "../api/evidence";

const labels: Record<string, string> = {
  UPLOADED: "Uploaded",
  SANITISATION_APPROVED: "Approved",
  SANITISATION_REJECTED: "Rejected",
  FAILED: "Failed",
};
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
  items,
  sanitisation,
  members,
  currentUserId,
  selectedId,
  onSelect,
}: {
  items: Evidence[];
  sanitisation: Record<number, Sanitisation>;
  members: Member[];
  currentUserId: number;
  selectedId: number | null;
  onSelect: (id: number) => void;
}) {
  if (items.length === 0)
    return (
      <section className="panel">
        <div className="panel-heading">Evidence</div>
        <div className="panel-body">
          <p>No evidence has been uploaded.</p>
        </div>
      </section>
    );
  return (
    <section className="panel">
      <div className="panel-heading">Evidence</div>
      <div className="panel-body evidence-table">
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
            {items.map((item) => (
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
                  {rejection(item, members) && (
                    <div className="rejection-notice">{rejection(item, members)}</div>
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
                  <span className={`status status-${item.status.toLowerCase()}`}>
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
      </div>
    </section>
  );
}
