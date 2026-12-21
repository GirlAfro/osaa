import { useState } from "react";

import {
  approveFinding,
  reopenFinding,
  returnFinding,
  submitFinding,
  type Finding,
  type FindingVersion,
} from "../api/findings";

type Props = {
  engagementId: number;
  finding: Finding;
  versions: FindingVersion[];
  userId: number;
  lead: boolean;
  assignmentAssessorId?: number;
  onChanged: () => Promise<void>;
  reviewMode?: boolean;
};
export function ReviewActions({
  engagementId,
  finding,
  versions,
  userId,
  lead,
  assignmentAssessorId,
  onChanged,
  reviewMode = false,
}: Props) {
  const [comment, setComment] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const canSubmit = finding.created_by === userId || assignmentAssessorId === userId || lead;
  const cannotApprove =
    finding.created_by === userId || versions.some((version) => version.changed_by === userId);
  if (reviewMode && finding.status !== "SUBMITTED") return null;
  async function run(action: () => Promise<unknown>, needsComment = false) {
    if (needsComment && !comment.trim()) {
      setError("A comment is required.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await action();
      setComment("");
      await onChanged();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="review-box">
      <h3>Review workflow</h3>
      {error && <div className="alert alert-danger">{error}</div>}
      {!reviewMode && finding.status === "DRAFT" && canSubmit && (
        <button
          className="btn btn-primary"
          disabled={busy}
          type="button"
          onClick={() => void run(() => submitFinding(engagementId, finding.id))}
        >
          Submit for review
        </button>
      )}
      {lead && finding.status === "SUBMITTED" && (
        <>
          {cannotApprove && (
            <p className="review-note">
              You cannot approve this workpaper because you authored or edited it.
            </p>
          )}
          <button
            className="btn btn-primary"
            disabled={busy || cannotApprove}
            type="button"
            onClick={() => void run(() => approveFinding(engagementId, finding.id))}
          >
            Approve
          </button>
          <input
            className="review-comment"
            placeholder="Return comment"
            value={comment}
            onChange={(e) => setComment(e.target.value)}
          />
          <button
            className="btn btn-danger"
            disabled={busy}
            type="button"
            onClick={() => void run(() => returnFinding(engagementId, finding.id, comment), true)}
          >
            Return
          </button>
        </>
      )}
      {!reviewMode && lead && finding.status === "APPROVED" && (
        <>
          <input
            className="review-comment"
            placeholder="Reopen comment"
            value={comment}
            onChange={(e) => setComment(e.target.value)}
          />
          <button
            className="btn btn-danger"
            disabled={busy}
            type="button"
            onClick={() => void run(() => reopenFinding(engagementId, finding.id, comment), true)}
          >
            Reopen
          </button>
        </>
      )}
    </section>
  );
}
