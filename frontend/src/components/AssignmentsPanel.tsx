import { useState } from "react";

import type { Criterion, Member } from "../api/engagements";
import type { Assignment } from "../api/workpapers";

type Props = {
  criteria: Criterion[];
  members: Member[];
  assignments: Assignment[];
  editable: boolean;
  onSave: (items: Array<{ criterion_id: number; assessor_user_id: number }>) => Promise<void>;
  onOpenWorkpaper?: (criterionId: number) => void;
};

export function AssignmentsPanel({
  criteria,
  members,
  assignments,
  editable,
  onSave,
  onOpenWorkpaper,
}: Props) {
  const [values, setValues] = useState<Record<number, string>>(() =>
    Object.fromEntries(
      assignments.map((item) => [item.criterion_id, String(item.assessor_user_id)]),
    ),
  );
  async function save() {
    await onSave(
      Object.entries(values)
        .filter(([, userId]) => userId)
        .map(([criterionId, userId]) => ({
          criterion_id: Number(criterionId),
          assessor_user_id: Number(userId),
        })),
    );
  }
  return (
    <section className="panel">
      <div className="panel-heading">Assignments</div>
      <div className="panel-body">
        {criteria.length === 0 ? (
          <p>No criteria are in the engagement scope.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Criterion</th>
                <th>Assessor</th>
                <th>Workpaper</th>
              </tr>
            </thead>
            <tbody>
              {criteria.map((criterion) => (
                <tr key={criterion.id}>
                  <td>
                    <strong>{criterion.requirement_id}</strong> {criterion.title}
                  </td>
                  <td>
                    <select
                      disabled={!editable}
                      value={values[criterion.id] ?? ""}
                      onChange={(e) => setValues({ ...values, [criterion.id]: e.target.value })}
                    >
                      <option value="">Unassigned</option>
                      {members
                        .filter((member) => member.role === "assessor" || member.role === "lead")
                        .map((member) => (
                          <option key={member.user_id} value={member.user_id}>
                            {member.full_name}
                          </option>
                        ))}
                    </select>
                  </td>
                  <td>
                    {onOpenWorkpaper && (
                      <button
                        className="link-button"
                        type="button"
                        onClick={() => onOpenWorkpaper(criterion.id)}
                      >
                        Open
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {editable && criteria.length > 0 && (
          <button className="btn btn-primary" type="button" onClick={() => void save()}>
            Save assignments
          </button>
        )}
      </div>
    </section>
  );
}
