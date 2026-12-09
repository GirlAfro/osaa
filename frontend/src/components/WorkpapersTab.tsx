import { useEffect, useState } from "react";
import { getFindings, type Finding, type Procedure } from "../api/findings";
import type { Criterion, Member } from "../api/engagements";
import type { Assignment, MyWorkpaper } from "../api/workpapers";
import { WorkpaperPanel } from "./WorkpaperPanel";

export type WorkpaperPrefill = {
  criterionId: number;
  narrative?: string;
  result?: string;
  procedures?: Procedure[];
  justification?: string;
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
  onProgressRefresh?: () => Promise<void>;
};

export function WorkpapersTab(props: Props) {
  const [findings, setFindings] = useState<Finding[]>([]);
  const [mine, setMine] = useState(!props.lead);
  const [selected, setSelected] = useState<number | null>(null);
  const [error, setError] = useState("");
  async function load() {
    try {
      setFindings(await getFindings(props.engagementId));
    } catch (e) {
      setError((e as Error).message);
    }
  }
  async function refresh() {
    await load();
    await props.onProgressRefresh?.();
  }
  useEffect(() => {
    void load();
  }, [props.engagementId]);
  useEffect(() => {
    if (props.initialCriterionId) {
      setMine(false);
      setSelected(props.initialCriterionId);
    }
  }, [props.initialCriterionId]);
  const myIds = new Set(props.myWorkpapers.map((item) => item.criterion_id));
  const rows = props.criteria.filter((c) => !mine || myIds.has(c.id));
  const findingFor = (id: number) => findings.find((item) => item.criterion_id === id);
  const open = (id: number) => {
    setMine(false);
    setSelected(id);
  };
  return (
    <>
      <section className="panel">
        <div className="panel-heading">Workpapers</div>
        <div className="panel-body">
          {error && <div className="alert alert-danger">{error}</div>}
          <label className="check-row">
            <input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} /> My
            workpapers
          </label>
          {rows.length === 0 ? (
            <p>No workpapers found.</p>
          ) : (
            <table>
              <thead>
                <tr>
                  <th>Criterion</th>
                  <th>Assigned assessor</th>
                  <th>Status</th>
                  <th>Result</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {rows.map((criterion) => {
                  const finding = findingFor(criterion.id);
                  const assignment = props.assignments.find(
                    (item) => item.criterion_id === criterion.id,
                  );
                  return (
                    <tr key={criterion.id}>
                      <td>
                        <strong>{criterion.requirement_id}</strong> {criterion.title}
                      </td>
                      <td>{assignment?.assessor_name ?? "Unassigned"}</td>
                      <td>{finding?.status ?? "NOT_STARTED"}</td>
                      <td>{finding?.result ?? "Not set"}</td>
                      <td>
                        <button
                          className="btn btn-small"
                          type="button"
                          onClick={() => open(criterion.id)}
                        >
                          Open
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
      {selected !== null && (
        <WorkpaperPanel
          engagementId={props.engagementId}
          assignments={props.assignments}
          members={props.members}
          userId={props.userId}
          lead={props.lead}
          criterion={props.criteria.find((c) => c.id === selected)!}
          finding={findingFor(selected)}
          prefill={props.prefill?.criterionId === selected ? props.prefill : undefined}
          onClose={() => setSelected(null)}
          onSaved={refresh}
        />
      )}
    </>
  );
}
