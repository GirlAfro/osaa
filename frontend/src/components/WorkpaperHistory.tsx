import { useEffect, useState } from "react";

import { getFindingVersions, type FindingVersion } from "../api/findings";
import type { Member } from "../api/engagements";

export function WorkpaperHistory({
  engagementId,
  findingId,
  members,
  onView,
}: {
  engagementId: number;
  findingId: number;
  members: Member[];
  onView: (version: FindingVersion) => void;
}) {
  const [versions, setVersions] = useState<FindingVersion[]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    void getFindingVersions(engagementId, findingId)
      .then(setVersions)
      .catch((e) => setError((e as Error).message));
  }, [engagementId, findingId]);
  return (
    <section className="panel">
      <div className="panel-heading">Version history</div>
      <div className="panel-body">
        {error && <div className="alert alert-danger">{error}</div>}
        {versions.length === 0 ? (
          <p>No version history.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Version</th>
                <th>Changed by</th>
                <th>When</th>
                <th>Result</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {versions.map((version) => (
                <tr key={version.id}>
                  <td>{version.version}</td>
                  <td>
                    {members.find((member) => member.user_id === version.changed_by)?.full_name ??
                      `User #${version.changed_by}`}
                  </td>
                  <td>{new Date(version.changed_at).toLocaleString()}</td>
                  <td>{version.result ?? "Not set"}</td>
                  <td>
                    <button className="link-button" type="button" onClick={() => onView(version)}>
                      View
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
}
