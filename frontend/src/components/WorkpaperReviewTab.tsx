import { useEffect, useMemo, useState } from "react";

import { getFindings, type Finding } from "../api/findings";
import type { Criterion, Member } from "../api/engagements";
import type { Assignment } from "../api/workpapers";
import { WorkpaperPanel } from "./WorkpaperPanel";

type StatusFilter = "ALL" | "SUBMITTED" | "RETURNED" | "APPROVED";

type Props = {
  engagementId: number;
  criteria: Criterion[];
  assignments: Assignment[];
  members: Member[];
  userId: number;
  onEvidence: (evidenceId: number) => void;
};

const statusOptions: Array<{ value: StatusFilter; label: string }> = [
  { value: "SUBMITTED", label: "Submitted" },
  { value: "ALL", label: "All" },
  { value: "RETURNED", label: "Returned" },
  { value: "APPROVED", label: "Approved" },
];

export function WorkpaperReviewTab({
  engagementId,
  criteria,
  assignments,
  members,
  userId,
  onEvidence,
}: Props) {
  const [findings, setFindings] = useState<Finding[]>([]);
  const [status, setStatus] = useState<StatusFilter>("SUBMITTED");
  const [assessorId, setAssessorId] = useState("");
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<Finding | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function load() {
    setLoading(true);
    setError("");
    try {
      setFindings(await getFindings(engagementId));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, [engagementId]);

  const criterionById = useMemo(
    () => new Map(criteria.map((criterion) => [criterion.id, criterion])),
    [criteria],
  );
  const assignmentByCriterion = useMemo(
    () => new Map(assignments.map((assignment) => [assignment.criterion_id, assignment])),
    [assignments],
  );
  const assessorNames = useMemo(() => {
    const names = new Map<number, string>();
    for (const member of members) names.set(member.user_id, member.full_name);
    return names;
  }, [members]);
  const assessorFor = (finding: Finding) =>
    assignmentByCriterion.get(finding.criterion_id)?.assessor_user_id ?? finding.created_by;
  const rows = useMemo(() => {
    const normalizedQuery = query.trim().toLowerCase();
    return findings
      .filter((finding) => status === "ALL" || finding.status === status)
      .filter((finding) => !assessorId || String(assessorFor(finding)) === assessorId)
      .filter((finding) => {
        if (!normalizedQuery) return true;
        const criterion = criterionById.get(finding.criterion_id);
        return `${criterion?.requirement_id ?? ""} ${criterion?.title ?? ""}`
          .toLowerCase()
          .includes(normalizedQuery);
      })
      .sort(
        (left, right) =>
          Date.parse(right.submitted_at ?? right.updated_at) -
            Date.parse(left.submitted_at ?? left.updated_at) ||
          right.id - left.id,
      );
  }, [assessorId, assignmentByCriterion, criterionById, findings, query, status]);
  const submittedCount = findings.filter((finding) => finding.status === "SUBMITTED").length;

  async function refreshAfterDecision() {
    setSelected(null);
    await load();
  }

  if (selected) {
    return (
      <>
        <button className="btn btn-small" type="button" onClick={() => setSelected(null)}>
          Back to review queue
        </button>
        <WorkpaperPanel
          key={`review-${selected.id}`}
          engagementId={engagementId}
          assignments={assignments}
          members={members}
          criteria={criteria}
          userId={userId}
          lead
          criterion={criterionById.get(selected.criterion_id)!}
          finding={selected}
          reviewMode
          onEvidence={onEvidence}
          onClose={() => setSelected(null)}
          onSaved={refreshAfterDecision}
        />
      </>
    );
  }

  return (
    <section className="panel">
      <div className="panel-heading">Workpaper Review</div>
      <div className="panel-body">
        {error && <div className="alert alert-danger">{error}</div>}
        <p>Workpapers awaiting review: {submittedCount}</p>
        <div className="form-grid">
          <label>
            Status
            <select value={status} onChange={(event) => setStatus(event.target.value as StatusFilter)}>
              {statusOptions.map((option) => (
                <option key={option.value} value={option.value}>{option.label}</option>
              ))}
            </select>
          </label>
          <label>
            Assessor
            <select value={assessorId} onChange={(event) => setAssessorId(event.target.value)}>
              <option value="">All assessors</option>
              {Array.from(new Set(findings.map(assessorFor)))
                .sort((left, right) => left - right)
                .map((id) => (
                  <option key={id} value={id}>{assessorNames.get(id) ?? `User #${id}`}</option>
                ))}
            </select>
          </label>
          <label>
            Requirement search
            <input value={query} onChange={(event) => setQuery(event.target.value)} />
          </label>
        </div>
        {loading ? (
          <p>Loading review queue...</p>
        ) : rows.length === 0 ? (
          <p>No workpapers match the selected filters.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>PCI DSS requirement</th>
                <th>Assigned assessor</th>
                <th>Version</th>
                <th>Result</th>
                <th>Review status</th>
                <th>Submitted</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((finding) => {
                const criterion = criterionById.get(finding.criterion_id);
                const assessorIdForFinding = assessorFor(finding);
                return (
                  <tr key={finding.id}>
                    <td><strong>{criterion?.requirement_id ?? "Unknown"}</strong> {criterion?.title}</td>
                    <td>{assessorNames.get(assessorIdForFinding) ?? `User #${assessorIdForFinding}`}</td>
                    <td>{finding.current_version}</td>
                    <td>{finding.result ?? "Not set"}</td>
                    <td><span className="status status-workpaper">{finding.status}</span></td>
                    <td>{finding.submitted_at ? new Date(finding.submitted_at).toLocaleString() : "—"}</td>
                    <td><button className="btn btn-small" type="button" onClick={() => setSelected(finding)}>Review</button></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
}
