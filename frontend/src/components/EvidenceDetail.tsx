import type { Evidence, Sanitisation } from "../api/evidence";
import { SanitisationReview } from "./SanitisationReview";

function safeText(text: string) {
  return text
    .split("[PAN_REDACTED]")
    .flatMap((part, index, parts) =>
      index === parts.length - 1 ? [part] : [part, <mark key={index}>[PAN_REDACTED]</mark>],
    );
}
function displayStatus(evidence: Evidence, result: Sanitisation | undefined, canDecide: boolean) {
  if (evidence.status === "SANITISATION_PENDING")
    return canDecide
      ? "Awaiting your review"
      : `Awaiting review by ${evidence.collected_by_name ?? "uploader"}`;
  if (evidence.status === "SANITISATION_APPROVED")
    return `Approved by ${result?.sanitisation_decided_by_name ?? evidence.sanitisation_decided_by_name ?? "reviewer"}`;
  if (evidence.status === "SANITISATION_REJECTED")
    return `Rejected by ${result?.sanitisation_decided_by_name ?? evidence.sanitisation_decided_by_name ?? "reviewer"}: ${result?.sanitisation_comment ?? evidence.sanitisation_comment ?? "No reason provided."}`;
  return evidence.status;
}

export function EvidenceDetail({
  evidence,
  result,
  rejectedByName,
  engagementId,
  canDecide,
  onChanged,
}: {
  evidence: Evidence;
  result: Sanitisation | undefined;
  rejectedByName: string | null;
  engagementId: number;
  canDecide: boolean;
  onChanged: () => Promise<void>;
}) {
  const rejection =
    evidence.status === "SANITISATION_REJECTED"
      ? `Rejected by ${rejectedByName ?? evidence.sanitisation_decided_by_name ?? `User #${evidence.sanitisation_decided_by ?? "unknown"}`} on ${evidence.sanitisation_decided_at ? new Date(evidence.sanitisation_decided_at).toLocaleString() : "unknown date"}: ${evidence.sanitisation_comment ?? "No reason provided."}`
      : "";
  return (
    <section className="panel evidence-detail">
      <div className="panel-heading">Evidence detail: {evidence.title}</div>
      <div className="panel-body">
        <p>
          <strong>Status:</strong> {displayStatus(evidence, result, canDecide)}
        </p>
        {rejection && <div className="rejection-notice">{rejection}</div>}
        {evidence.pages.length === 0 ? (
          <p>No sanitised pages are available.</p>
        ) : (
          evidence.pages.map((page) => (
            <article className="evidence-page" key={page.id}>
              <h3>
                Page {page.page_number}{" "}
                <span className="form-hint">
                  {page.method === "ocr" ? "OCR used" : "Text extraction"}
                </span>
              </h3>
              <div className="sanitised-text">{safeText(page.text)}</div>
            </article>
          ))
        )}
        <SanitisationReview
          engagementId={engagementId}
          evidence={evidence}
          result={result}
          canDecide={canDecide}
          onChanged={onChanged}
        />
      </div>
    </section>
  );
}
