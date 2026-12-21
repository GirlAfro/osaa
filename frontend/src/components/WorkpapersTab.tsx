import { useEffect, useState } from "react";
import { getFindings, selectCurrentFinding, type Finding, type Procedure } from "../api/findings";
import type { Criterion, Member } from "../api/engagements";
import type { Assignment, MyWorkpaper } from "../api/workpapers";
import { WorkpaperPanel } from "./WorkpaperPanel";

export type WorkpaperPrefill = {
  criterionId: number;
  narrative?: string;
  result?: string;
  procedures?: Procedure[];
  justification?: string;
  evidenceIds?: number[];
  sourceChatMessageId?: number;
};
type Props = {
  engagementId: number;
  criteria: Criterion[];
  assignments: Assignment[];
  myWorkpapers: MyWorkpaper[];
  members: Member[];
  userId: number;
  lead: boolean;
  initialCriterionId?: number | null;
  prefill?: WorkpaperPrefill | null;
  onOpened: () => void;
  onProgressRefresh?: () => Promise<void>;
};
type StatusFilter = "ALL" | "NOT_STARTED" | "DRAFT" | "SUBMITTED" | "RETURNED" | "APPROVED";
type WorkpaperRow = { criterion: Criterion; finding?: Finding };
type SelectedWorkpaper = WorkpaperRow & { prefill?: WorkpaperPrefill };

const statusOptions: Array<{ value: StatusFilter; label: string }> = [
  { value: "ALL", label: "All" },
  { value: "NOT_STARTED", label: "Not started" },
  { value: "DRAFT", label: "Draft" },
  { value: "SUBMITTED", label: "Submitted" },
  { value: "RETURNED", label: "Returned" },
  { value: "APPROVED", label: "Approved" },
];

function actionLabel(status: string) {
  if (status === "NOT_STARTED") return "Start workpaper";
  if (status === "DRAFT") return "Continue editing";
  if (status === "RETURNED") return "Revise";
  return "View";
}

export function WorkpapersTab(props: Props) {
  const [findings, setFindings] = useState<Finding[]>([]);
  const [mine, setMine] = useState(!props.lead);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("ALL");
  const [selected, setSelected] = useState<SelectedWorkpaper | null>(null);
  const [error, setError] = useState("");
  const [findingsLoaded, setFindingsLoaded] = useState(false);
  async function load() {
    try {
      setFindings(await getFindings(props.engagementId));
      setFindingsLoaded(true);
    } catch (e) {
      setError((e as Error).message);
    }
  }
  async function refresh() {
    await load();
    await props.onProgressRefresh?.();
  }
  useEffect(() => {
    setFindingsLoaded(false);
    setSelected(null);
    void load();
  }, [props.engagementId]);

  function findingForOpening(criterionId: number) {
    const editable = findings.filter(
      (finding) =>
        finding.criterion_id === criterionId &&
        (finding.status === "DRAFT" || finding.status === "RETURNED"),
    );
    return selectCurrentFinding(editable, criterionId) ?? selectCurrentFinding(findings, criterionId);
  }

  useEffect(() => {
    if (!findingsLoaded || !props.initialCriterionId || selected !== null) return;
    const criterion = props.criteria.find((item) => item.id === props.initialCriterionId);
    if (!criterion) return;
    setSelected({
      criterion,
      finding: findingForOpening(criterion.id),
      prefill: props.prefill?.criterionId === criterion.id ? props.prefill : undefined,
    });
    props.onOpened();
  }, [findings, findingsLoaded, props.criteria, props.initialCriterionId, selected, props.prefill, props.onOpened]);

  const myIds = new Set(props.myWorkpapers.map((item) => item.criterion_id));
  const criteria = props.criteria.filter((criterion) => !mine || myIds.has(criterion.id));
  const rows: WorkpaperRow[] = criteria.flatMap((criterion) => {
    const matches = findings.filter((finding) => finding.criterion_id === criterion.id);
    return matches.length > 0
      ? matches.map((finding) => ({ criterion, finding }))
      : [{ criterion }];
  });
  const visibleRows = rows.filter((row) => {
    const rowStatus = row.finding?.status ?? "NOT_STARTED";
    return statusFilter === "ALL" || rowStatus === statusFilter;
  });
  const open = (row: WorkpaperRow) => setSelected(row);
  return (
    <>
      <section className="panel">
        <div className="panel-heading">Workpapers</div>
        <div className="panel-body">
          {error && <div className="alert alert-danger">{error}</div>}
          <div className="form-grid">
            <label className="check-row">
              <input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} /> My
              workpapers
            </label>
            <label>
              Status
              <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value as StatusFilter)}>
                {statusOptions.map((option) => (
                  <option key={option.value} value={option.value}>{option.label}</option>
                ))}
              </select>
            </label>
          </div>
          {visibleRows.length === 0 ? (
            <p>No workpapers match the selected filters.</p>
          ) : (
            <table>
              <thead>
                <tr>
                  <th>Requirement</th>
                  <th>Assigned assessor</th>
                  <th>Status</th>
                  <th>Version</th>
                  <th>Result</th>
                  <th>Available action</th>
                </tr>
              </thead>
              <tbody>
                {visibleRows.map((row) => {
                  const assignment = props.assignments.find(
                    (item) => item.criterion_id === row.criterion.id,
                  );
                  const status = row.finding?.status ?? "NOT_STARTED";
                  return (
                    <tr key={row.finding?.id ?? `criterion-${row.criterion.id}`}>
                      <td><strong>{row.criterion.requirement_id}</strong> {row.criterion.title}</td>
                      <td>{assignment?.assessor_name ?? "Unassigned"}</td>
                      <td><span className="status status-workpaper">{status}</span></td>
                      <td>{row.finding?.current_version ?? "—"}</td>
                      <td>{row.finding?.result ?? "Not set"}</td>
                      <td>
                        <button className="btn btn-small" type="button" onClick={() => open(row)}>
                          {actionLabel(status)}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
      </section>
      {selected && (
        <WorkpaperPanel
          key={selected.finding ? `finding-${selected.finding.id}` : `new-${selected.criterion.id}`}
          engagementId={props.engagementId}
          assignments={props.assignments}
          members={props.members}
          criteria={props.criteria}
          userId={props.userId}
          lead={props.lead}
          criterion={selected.criterion}
          finding={selected.finding}
          prefill={selected.prefill}
          onClose={() => setSelected(null)}
          onSaved={refresh}
        />
      )}
    </>
  );
}
