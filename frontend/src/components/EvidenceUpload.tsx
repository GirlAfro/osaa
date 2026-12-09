import { useState } from "react";

import { uploadEvidence } from "../api/evidence";
import type { Criterion } from "../api/engagements";

export function EvidenceUpload({
  engagementId,
  criteria,
  onUploaded,
}: {
  engagementId: number;
  criteria: Criterion[];
  onUploaded: () => Promise<void>;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [criterionId, setCriterionId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    setMessage("");
    if (!file) {
      setError("Choose a PDF, PNG, or JPEG file.");
      return;
    }
    if (file.size > 25 * 1024 * 1024) {
      setError("The file is larger than the 25 MB limit.");
      return;
    }
    setBusy(true);
    try {
      await uploadEvidence(engagementId, file, criterionId ? Number(criterionId) : undefined);
      setMessage("Evidence uploaded and queued for sanitisation.");
      setFile(null);
      await onUploaded();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Evidence upload failed.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="panel">
      <div className="panel-heading">Upload evidence</div>
      <div className="panel-body">
        <p className="form-hint">Maximum 25 MB. Allowed types: PDF, PNG, JPEG.</p>
        {error && <div className="alert alert-danger">{error}</div>}
        {message && <div className="alert alert-success">{message}</div>}
        <form onSubmit={submit} className="evidence-upload-form">
          <label>
            File
            <input
              type="file"
              accept="application/pdf,image/png,image/jpeg"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            />
          </label>
          <label>
            Criterion (optional)
            <select value={criterionId} onChange={(e) => setCriterionId(e.target.value)}>
              <option value="">General evidence</option>
              {criteria.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.requirement_id} {item.title}
                </option>
              ))}
            </select>
          </label>
          <button className="btn btn-primary" disabled={busy} type="submit">
            {busy ? "Uploading..." : "Upload"}
          </button>
        </form>
      </div>
    </section>
  );
}
