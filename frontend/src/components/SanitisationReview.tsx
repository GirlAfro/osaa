import { useState } from "react";

import {
  approveSanitisation,
  rejectSanitisation,
  type Evidence,
  type Sanitisation,
} from "../api/evidence";

export function SanitisationReview({
  engagementId,
  evidence,
  result,
  canDecide,
  onChanged,
}: {
  engagementId: number;
  evidence: Evidence;
  result: Sanitisation | undefined;
  canDecide: boolean;
  onChanged: () => Promise<void>;
}) {
  const [reason, setReason] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  if (!canDecide || evidence.status !== "SANITISATION_PENDING") return null;
  async function act(action: () => Promise<unknown>, success: string) {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await action();
      setMessage(success);
      await onChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Sanitisation action failed.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="review-box">
      <h3>Sanitisation review</h3>
      {result?.manual_check_required && (
        <label className="check-row">
          <input
            type="checkbox"
            checked={confirmed}
            onChange={(e) => setConfirmed(e.target.checked)}
          />
          I completed the required manual check.
        </label>
      )}
      {error && <div className="alert alert-danger">{error}</div>}
      {message && <div className="alert alert-success">{message}</div>}
      <button
        className="btn btn-primary"
        disabled={busy || (result?.manual_check_required && !confirmed)}
        type="button"
        onClick={() =>
          void act(
            () => approveSanitisation(engagementId, evidence.id, confirmed),
            "Evidence approved.",
          )
        }
      >
        Approve
      </button>
      <label className="reject-label">
        Rejection reason
        <input value={reason} onChange={(e) => setReason(e.target.value)} />
      </label>
      <button
        className="btn btn-danger"
        disabled={busy || !reason.trim()}
        type="button"
        onClick={() =>
          void act(
            () => rejectSanitisation(engagementId, evidence.id, reason),
            "Evidence rejected.",
          )
        }
      >
        Reject
      </button>
    </div>
  );
}
