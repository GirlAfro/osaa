import { useEffect, useState } from "react";
import type { Criterion, Member } from "../api/engagements";
import {
  createFinding,
  editFinding,
  getFindingVersions,
  getFindings,
  type Finding,
  type FindingPatch,
  type FindingVersion,
  type Procedure,
} from "../api/findings";
import { getEvidence, type Evidence } from "../api/evidence";
import type { Assignment } from "../api/workpapers";
import type { WorkpaperPrefill } from "./WorkpapersTab";
import { ReviewActions } from "./ReviewActions";
import { WorkpaperHistory } from "./WorkpaperHistory";

type Props = {
  engagementId: number;
  assignments: Assignment[];
  members: Member[];
  userId: number;
  lead: boolean;
  criterion: Criterion;
  finding?: Finding;
  prefill?: WorkpaperPrefill;
  textSource?: string;
  onClose: () => void;
  onSaved: () => Promise<void>;
};
const results = [
  ["IN_PLACE", "In place"],
  ["NOT_IN_PLACE", "Not in place"],
  ["NOT_APPLICABLE", "Not applicable"],
  ["NOT_TESTED", "Not tested"],
] as const;

export function WorkpaperPanel({
  engagementId,
  assignments,
  members,
  userId,
  lead,
  criterion,
  finding: initial,
  prefill,
  textSource,
  onClose,
  onSaved,
}: Props) {
  const [finding, setFinding] = useState(initial);
  const [evidence, setEvidence] = useState<Evidence[]>([]);
  const [versions, setVersions] = useState<FindingVersion[]>([]);
  const [result, setResult] = useState(initial?.result ?? prefill?.result ?? "");
  const [narrative, setNarrative] = useState(initial?.narrative ?? prefill?.narrative ?? "");
  const [notes, setNotes] = useState(initial?.notes ?? "");
  const [justification, setJustification] = useState(
    initial?.justification ?? prefill?.justification ?? "",
  );
  const [evidenceIds, setEvidenceIds] = useState<number[]>(initial?.evidence_ids ?? []);
  const [procedures, setProcedures] = useState<Procedure[]>(
    initial?.procedures ??
      prefill?.procedures ?? [{ procedure_ref: "", response: "", evidence_ids: [] }],
  );
  const [sourceId, setSourceId] = useState(prefill?.sourceChatMessageId ?? null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [view, setView] = useState<FindingVersion | null>(null);
  useEffect(() => {
    void getEvidence(engagementId)
      .then((items) => setEvidence(items.filter((item) => item.status === "SANITISATION_APPROVED")))
      .catch((e) => setError((e as Error).message));
  }, [engagementId]);
  useEffect(() => {
    if (finding)
      void getFindingVersions(engagementId, finding.id)
        .then(setVersions)
        .catch((e) => setError((e as Error).message));
  }, [engagementId, finding]);
  const assignment = assignments.find((item) => item.criterion_id === criterion.id);
  const canEdit =
    (!finding || finding.status === "DRAFT" || finding.status === "RETURNED") &&
    (lead || !assignment || assignment.assessor_user_id === userId);
  const updateProcedure = (index: number, patch: Partial<Procedure>) =>
    setProcedures((items) =>
      items.map((item, current) => (current === index ? { ...item, ...patch } : item)),
    );
  async function save() {
    setError("");
    setMessage("");
    if (result === "NOT_APPLICABLE" && !justification.trim()) {
      setError("Justification is required for Not applicable.");
      return;
    }
    const body: FindingPatch = {
      narrative,
      notes,
      justification,
      procedures: procedures.filter((item) => item.procedure_ref.trim() || item.response.trim()),
      evidence_ids: evidenceIds,
    };
    if (result) body.result = result as FindingPatch["result"];
    try {
      const updated = finding
        ? await editFinding(engagementId, finding.id, body)
        : await createFinding(
            engagementId,
            criterion.id,
            sourceId ? { ...body, source_chat_message_id: sourceId } : body,
          );
      setFinding(updated);
      setSourceId(null);
      setMessage("Draft saved.");
      await onSaved();
      if (!finding) void getFindingVersions(engagementId, updated.id).then(setVersions);
    } catch (e) {
      setError((e as Error).message);
    }
  }
  async function changed() {
    const fresh = finding ? await getFindings(engagementId) : [];
    const next = fresh.find((item) => item.criterion_id === criterion.id);
    if (next) setFinding(next);
    await onSaved();
  }
  const source = finding?.text_source ?? textSource ?? "MANUAL";
  const sourceLabel =
    source === "AI_SUGGESTION"
      ? "AI suggestion"
      : source === "AI_SUGGESTION_EDITED"
        ? "AI suggestion (edited)"
        : "Manual";
  return (
    <section className="panel workpaper-panel">
      <div className="panel-heading">
        <button className="link-button" type="button" onClick={onClose}>
          ← Workpapers
        </button>
        <h2>
          {criterion.requirement_id} — {criterion.title}
        </h2>
      </div>
      <div className="panel-body">
        {error && <div className="alert alert-danger">{error}</div>}
        {message && <div className="alert alert-success">{message}</div>}
        <div className="criterion-context">
          <p>{criterion.requirement_text}</p>
          <p>
            <strong>Assessment question:</strong> {criterion.assessment_question}
          </p>
        </div>
        {view ? (
          <VersionPreview version={view} onClose={() => setView(null)} />
        ) : (
          <>
            <div className="form-grid">
              <label>
                Result
                <select
                  disabled={!canEdit}
                  value={result}
                  onChange={(e) => setResult(e.target.value)}
                >
                  <option value="">Select result</option>
                  {results.map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Evidence references
                <select
                  multiple
                  disabled={!canEdit}
                  value={evidenceIds.map(String)}
                  onChange={(e) =>
                    setEvidenceIds(
                      Array.from(e.target.selectedOptions, (option) => Number(option.value)),
                    )
                  }
                >
                  {evidence.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.title} (E{item.id})
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <label>
              Narrative
              <textarea
                disabled={!canEdit}
                value={narrative}
                onChange={(e) => setNarrative(e.target.value)}
              />
            </label>
            <label>
              Notes
              <textarea
                disabled={!canEdit}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
              />
            </label>
            <label>
              Justification
              <textarea
                disabled={!canEdit}
                value={justification}
                onChange={(e) => setJustification(e.target.value)}
              />
            </label>
            <ProcedureRows
              procedures={procedures}
              evidence={evidence}
              disabled={!canEdit}
              update={updateProcedure}
              add={() =>
                setProcedures((items) => [
                  ...items,
                  { procedure_ref: "", response: "", evidence_ids: [] },
                ])
              }
              remove={(index) =>
                setProcedures((items) => items.filter((_, current) => current !== index))
              }
            />
            {canEdit && (
              <button className="btn btn-primary" type="button" onClick={() => void save()}>
                Save draft
              </button>
            )}
          </>
        )}
      </div>
      {finding && (
        <>
          <p>
            Status: <span className="status status-workpaper">{finding.status}</span> · Version{" "}
            {finding.current_version} · Text source {sourceLabel}
          </p>
          <ReviewActions
            engagementId={engagementId}
            finding={finding}
            versions={versions}
            userId={userId}
            lead={lead}
            assignmentAssessorId={assignment?.assessor_user_id}
            onChanged={changed}
          />
          <WorkpaperHistory
            engagementId={engagementId}
            findingId={finding.id}
            members={members}
            onView={setView}
          />
        </>
      )}
    </section>
  );
}
function ProcedureRows({
  procedures,
  evidence,
  disabled,
  update,
  add,
  remove,
}: {
  procedures: Procedure[];
  evidence: Evidence[];
  disabled: boolean;
  update: (index: number, patch: Partial<Procedure>) => void;
  add: () => void;
  remove: (index: number) => void;
}) {
  return (
    <section className="procedure-box">
      <h3>Procedures</h3>
      {procedures.map((item, index) => (
        <div className="procedure-row" key={index}>
          <input
            disabled={disabled}
            placeholder="Procedure reference"
            value={item.procedure_ref}
            onChange={(e) => update(index, { procedure_ref: e.target.value })}
          />
          <textarea
            disabled={disabled}
            placeholder="Response"
            value={item.response}
            onChange={(e) => update(index, { response: e.target.value })}
          />
          <select
            multiple
            disabled={disabled}
            value={item.evidence_ids.map(String)}
            onChange={(e) =>
              update(index, {
                evidence_ids: Array.from(e.target.selectedOptions, (option) =>
                  Number(option.value),
                ),
              })
            }
          >
            {evidence.map((entry) => (
              <option key={entry.id} value={entry.id}>
                {entry.title} (E{entry.id})
              </option>
            ))}
          </select>
          <button
            className="btn btn-small"
            disabled={disabled}
            type="button"
            onClick={() => remove(index)}
          >
            Remove
          </button>
        </div>
      ))}
      <button className="btn btn-small" disabled={disabled} type="button" onClick={add}>
        Add procedure
      </button>
    </section>
  );
}
function VersionPreview({ version, onClose }: { version: FindingVersion; onClose: () => void }) {
  return (
    <section className="version-preview">
      <h3>Version {version.version} (read only)</h3>
      <p>
        <strong>Result:</strong> {version.result ?? "Not set"}
      </p>
      <p>
        <strong>Narrative:</strong> {version.narrative || "—"}
      </p>
      <p>
        <strong>Notes:</strong> {version.notes || "—"}
      </p>
      <p>
        <strong>Justification:</strong> {version.justification || "—"}
      </p>
      <button className="btn btn-small" type="button" onClick={onClose}>
        Close version
      </button>
    </section>
  );
}
