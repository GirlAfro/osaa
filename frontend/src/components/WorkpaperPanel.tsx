import { useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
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
  criteria: Criterion[];
  userId: number;
  lead: boolean;
  criterion: Criterion;
  finding?: Finding;
  prefill?: WorkpaperPrefill;
  textSource?: string;
  onClose: () => void;
  onSaved: () => Promise<void>;
  reviewMode?: boolean;
  onEvidence?: (evidenceId: number) => void;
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
  criteria,
  userId,
  lead,
  criterion,
  finding: initial,
  prefill: incoming,
  textSource,
  onClose,
  onSaved,
  reviewMode = false,
  onEvidence,
}: Props) {
  const [finding, setFinding] = useState(initial);
  const prefill = initial ? undefined : incoming;
  const [confirmApply, setConfirmApply] = useState(Boolean(initial && incoming));
  const transferPanel = useRef<HTMLElement>(null);
  useEffect(() => {
    if (incoming) transferPanel.current?.scrollIntoView({ block: "start" });
  }, [incoming, confirmApply]);
  const [evidence, setEvidence] = useState<Evidence[]>([]);
  const [versions, setVersions] = useState<FindingVersion[]>([]);
  const [result, setResult] = useState(initial?.result ?? prefill?.result ?? "");
  const [narrative, setNarrative] = useState(initial?.narrative ?? prefill?.narrative ?? "");
  const [notes, setNotes] = useState(initial?.notes ?? "");
  const [justification, setJustification] = useState(
    initial?.justification ?? prefill?.justification ?? "",
  );
  const [evidenceIds, setEvidenceIds] = useState<number[]>(initial?.evidence_ids ?? prefill?.evidenceIds ?? []);
  const [procedures, setProcedures] = useState<Procedure[]>(
    initial?.procedures ??
      prefill?.procedures ?? [{ procedure_ref: "", response: "", evidence_ids: [] }],
  );
  const [sourceId, setSourceId] = useState(prefill?.sourceChatMessageId ?? null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [view, setView] = useState<FindingVersion | null>(null);
  const [showEvidencePicker, setShowEvidencePicker] = useState(false);
  const [pickerSelection, setPickerSelection] = useState<Set<number>>(new Set());
  const addEvidenceButtonRef = useRef<HTMLButtonElement>(null);

  function closeEvidencePicker() {
    setShowEvidencePicker(false);
    window.setTimeout(() => addEvidenceButtonRef.current?.focus(), 0);
  }
  useEffect(() => {
    let active = true;
    void getEvidence(engagementId)
      .then((items) => {
        if (!active) return;
        setEvidence(items);
        if (!finding && !prefill) {
          setEvidenceIds(
            items
              .filter(
                (item) =>
                  item.status === "SANITISATION_APPROVED" &&
                  item.criterion_id === criterion.id,
              )
              .map((item) => item.id),
          );
        }
      })
      .catch((e) => setError((e as Error).message));
    return () => {
      active = false;
    };
  }, [engagementId, criterion.id, finding?.id]);
  useEffect(() => {
    if (finding)
      void getFindingVersions(engagementId, finding.id)
        .then(setVersions)
        .catch((e) => setError((e as Error).message));
  }, [engagementId, finding]);
  const assignment = assignments.find((item) => item.criterion_id === criterion.id);
  const assessorId = assignment?.assessor_user_id ?? finding?.created_by;
  const assessorName = members.find((member) => member.user_id === assessorId)?.full_name;
  const eligibleEvidence = evidence.filter((item) => item.status === "SANITISATION_APPROVED");
  const selectedEvidence = evidence.filter((item) => evidenceIds.includes(item.id));
  const canEdit =
    !reviewMode &&
    (!finding || finding.status === "DRAFT" || finding.status === "RETURNED") &&
    (lead || !assignment || assignment.assessor_user_id === userId);
  function applySuggestion() {
    if (!incoming || !canEdit) return;
    setResult(incoming.result ?? "");
    setNarrative(incoming.narrative ?? "");
    setJustification(incoming.justification ?? "");
    setProcedures(incoming.procedures ?? []);
    setEvidenceIds(incoming.evidenceIds ?? []);
    setSourceId(incoming.sourceChatMessageId ?? null);
    setConfirmApply(false);
  }
  function discardSuggestion() {
    setError("");
    setMessage("");
    setResult(finding?.result ?? "");
    setNarrative(finding?.narrative ?? "");
    setJustification(finding?.justification ?? "");
    setProcedures(finding?.procedures ?? []);
    setEvidenceIds(finding?.evidence_ids ?? []);
    setSourceId(null);
  }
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
    if (sourceId != null) body.source_chat_message_id = sourceId;
    setSaving(true);
    try {
      const updated = finding
        ? await editFinding(engagementId, finding.id, body)
        : await createFinding(engagementId, criterion.id, body);
      setFinding(updated);
      setSourceId(null);
      setMessage(`Draft saved as version ${updated.current_version}.`);
      await onSaved();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  }
  async function changed() {
    const fresh = finding ? await getFindings(engagementId) : [];
    const next = fresh.find((item) => item.id === finding?.id);
    if (next) setFinding(next);
    await onSaved();
  }
  if (confirmApply && canEdit) {
    return (
      <section ref={transferPanel} className="panel workpaper-panel" aria-label="Confirm AI suggestion">
        <div className="panel-body">
          <h2>Apply AI suggestion to {criterion.requirement_id}?</h2>
          <p>
            This replaces the result, narrative, procedures, justification, evidence selection
            and current AI source. Your notes and previous saved versions are preserved.
            Review the changes before choosing Save draft.
          </p>
          <button type="button" className="btn" onClick={() => setConfirmApply(false)}>Cancel</button>{" "}
          <button type="button" className="btn btn-primary" onClick={applySuggestion}>
            Apply suggestion
          </button>
        </div>
      </section>
    );
  }
  const source = finding?.text_source ?? textSource ?? "MANUAL";
  const sourceLabel =
    source === "AI_SUGGESTION"
      ? "AI suggestion"
      : source === "AI_SUGGESTION_EDITED"
        ? "AI suggestion (edited)"
        : "Manual";
  return (
    <section ref={transferPanel} className="panel workpaper-panel">
      <div className="panel-heading">
        <button className="link-button" type="button" onClick={onClose}>
          ← Workpapers
        </button>
        <h2>
          {criterion.requirement_id} — {criterion.title}
        </h2>
      </div>
      <div className="panel-body">
        {error && (!canEdit || view) && <div className="alert alert-danger">{error}</div>}
        {incoming && !canEdit && (
          <p role="alert">This workpaper is read-only. The AI suggestion was not applied.</p>
        )}
        <div className="criterion-context">
          <p>{criterion.requirement_text}</p>
          <p>
            <strong>Assessment question:</strong> {criterion.assessment_question}
          </p>
        </div>
        {finding?.status === "RETURNED" && (
          <section className="alert alert-warning">
            <strong>Returned for revision</strong>
            {finding.review_comment && <p>{finding.review_comment}</p>}
            {finding.reviewed_by && (
              <p>Reviewer: {members.find((member) => member.user_id === finding.reviewed_by)?.full_name ?? `User #${finding.reviewed_by}`}</p>
            )}
            {finding.reviewed_at && <p>Returned: {new Date(finding.reviewed_at).toLocaleString()}</p>}
          </section>
        )}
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
              <EvidenceReferences
                criteria={criteria}
                evidence={selectedEvidence}
                canEdit={canEdit}
                addButtonRef={addEvidenceButtonRef}
                picker={showEvidencePicker ? (
                  <EvidenceReferencePicker
                    criteria={criteria}
                    evidence={eligibleEvidence}
                    currentUserId={userId}
                    selectedIds={pickerSelection}
                    onSelectionChange={setPickerSelection}
                    onAdd={() => {
                      setEvidenceIds(Array.from(pickerSelection));
                      closeEvidencePicker();
                    }}
                    onCancel={closeEvidencePicker}
                  />
                ) : null}
                onAdd={() => {
                  setPickerSelection(new Set(evidenceIds));
                  setShowEvidencePicker(true);
                }}
                onRemove={(id) =>
                  setEvidenceIds((ids) => ids.filter((evidenceId) => evidenceId !== id))
                }
                onEvidence={onEvidence}
              />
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
              evidence={eligibleEvidence}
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
              <div>
                <button className="btn btn-primary" type="button" disabled={saving} onClick={() => void save()}>
                  {saving ? "Saving…" : "Save draft"}
                </button>{" "}
                {sourceId != null && (
                  <button type="button" className="btn btn-small" disabled={saving} onClick={discardSuggestion}>
                    Discard AI suggestion
                  </button>
                )}
                {error && <div role="alert" className="alert alert-danger">{error}</div>}
                {message && <div role="status" className="alert alert-success">{message}</div>}
              </div>
            )}
          </>
        )}
      </div>
      {finding && (
        <>
          <p>Assessor: {assessorName ?? `User #${finding.created_by}`}</p>
          <p>
            Status: <span className="status status-workpaper">{finding.status}</span> · Version{" "}
            {finding.current_version} · Saved text source {sourceLabel}
          </p>
          {sourceId == null && (
            <ReviewActions
              engagementId={engagementId}
              finding={finding}
              versions={versions}
              userId={userId}
              lead={lead}
              assignmentAssessorId={assignment?.assessor_user_id}
              onChanged={changed}
              reviewMode={reviewMode}
            />
          )}
          {finding.review_comment && finding.status !== "RETURNED" && (
            <div className="review-comment-display">
              <strong>Existing review comment:</strong> {finding.review_comment}
            </div>
          )}
          <WorkpaperHistory
            key={finding.current_version}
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

function requirementLabel(item: Evidence, criteria: Criterion[]) {
  const criterion = criteria.find((entry) => entry.id === item.criterion_id);
  return criterion ? `${criterion.requirement_id} — ${criterion.title}` : "General";
}

function EvidenceReferences({
  criteria,
  evidence,
  canEdit,
  addButtonRef,
  picker,
  onEvidence,
  onAdd,
  onRemove,
}: {
  criteria: Criterion[];
  evidence: Evidence[];
  canEdit: boolean;
  addButtonRef: { current: HTMLButtonElement | null };
  picker: ReactNode;
  onEvidence?: (evidenceId: number) => void;
  onAdd: () => void;
  onRemove: (id: number) => void;
}) {
  return (
    <section className="evidence-references">
      <div className="form-grid">
        <h3>Evidence references ({evidence.length})</h3>
        <button ref={addButtonRef} className="btn btn-small" type="button" disabled={!canEdit} onClick={onAdd}>
          + Add evidence reference
        </button>
      </div>
      {picker}
      {evidence.length === 0 ? (
        <p>No evidence references added.</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th>Evidence</th>
              <th>Requirement</th>
              <th>Uploader</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {evidence.map((item) => (
              <tr key={item.id}>
                <td>E{item.id} — {item.title}</td>
                <td>{requirementLabel(item, criteria)}</td>
                <td>{item.collected_by_name ?? `User #${item.collected_by}`}</td>
                <td>
                  {onEvidence && (
                    <button className="link-button" type="button" onClick={() => onEvidence(item.id)}>
                      View evidence
                    </button>
                  )}
                  <button
                    className="btn btn-small"
                    type="button"
                    disabled={!canEdit}
                    onClick={() => onRemove(item.id)}
                  >
                    Remove
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function EvidenceReferencePicker({
  criteria,
  evidence,
  currentUserId,
  selectedIds,
  onSelectionChange,
  onAdd,
  onCancel,
}: {
  criteria: Criterion[];
  evidence: Evidence[];
  currentUserId: number;
  selectedIds: Set<number>;
  onSelectionChange: (ids: Set<number>) => void;
  onAdd: () => void;
  onCancel: () => void;
}) {
  const searchRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    searchRef.current?.focus();
  }, []);

  const [query, setQuery] = useState("");
  const [criterionId, setCriterionId] = useState("");
  const [myUploads, setMyUploads] = useState(false);
  const filtered = useMemo(() => {
    const text = query.trim().toLowerCase();
    return evidence.filter((item) => {
      const criterion = criteria.find((entry) => entry.id === item.criterion_id);
      const searchable = [
        item.title,
        String(item.id),
        `e${item.id}`,
        criterion?.requirement_id ?? "",
      ].join(" ").toLowerCase();
      return (
        (!text || searchable.includes(text)) &&
        (!criterionId ||
          (criterionId === "general" ? item.criterion_id == null : String(item.criterion_id) === criterionId)) &&
        (!myUploads || item.collected_by === currentUserId)
      );
    });
  }, [criteria, criterionId, currentUserId, evidence, myUploads, query]);
  return (
    <section className="panel evidence-reference-picker">
      <div className="panel-heading">Add evidence reference</div>
      <div className="panel-body">
        <div className="form-grid">
          <label>
            Search by filename, evidence ID or requirement
            <input
              ref={searchRef}
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") event.preventDefault();
              }}
              placeholder="Search by filename, evidence ID or requirement"
            />
          </label>
          <label>
            Requirement
            <select value={criterionId} onChange={(event) => setCriterionId(event.target.value)}>
              <option value="">All requirements</option>
              {criteria.map((criterion) => (
                <option key={criterion.id} value={criterion.id}>
                  {criterion.requirement_id} — {criterion.title}
                </option>
              ))}
              <option value="general">General evidence</option>
            </select>
          </label>
        </div>
        <label className="check-row">
          <input
            type="checkbox"
            checked={myUploads}
            onChange={(event) => setMyUploads(event.target.checked)}
          />
          My uploads
        </label>
        {filtered.length === 0 ? (
          <p>No approved evidence matches the selected filters.</p>
        ) : (
          <div>
            {filtered.map((item) => (
              <label className="check-row" key={item.id}>
                <input
                  type="checkbox"
                  checked={selectedIds.has(item.id)}
                  onChange={(event) => {
                    const next = new Set(selectedIds);
                    if (event.target.checked) next.add(item.id);
                    else next.delete(item.id);
                    onSelectionChange(next);
                  }}
                />
                E{item.id} — {item.title} ({requirementLabel(item, criteria)})
              </label>
            ))}
          </div>
        )}
        <button className="btn btn-primary" type="button" onClick={onAdd}>
          Add selected
        </button>{" "}
        <button className="btn btn-small" type="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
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
      <p>
        <strong>Text source:</strong> {version.text_source}
      </p>
      <p>
        <strong>Procedures:</strong>{" "}
        {version.procedures?.map((procedure) => `${procedure.procedure_ref}: ${procedure.response}`).join(" · ") || "None"}
      </p>
      <p>
        <strong>Evidence references:</strong> {version.evidence_ids.map((id) => `E${id}`).join(", ") || "None"}
      </p>
      <button className="btn btn-small" type="button" onClick={onClose}>
        Close version
      </button>
    </section>
  );
}
