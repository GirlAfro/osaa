import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { getEngagements, getProgress, hasAssessmentActivity, type Engagement } from "../api/engagements";
import { useAuth } from "../auth/AuthContext";
import { EngagementCreatePanel } from "../components/EngagementCreatePanel";
import { Layout } from "../components/Layout";

export function EngagementsPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [items, setItems] = useState<Engagement[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  useEffect(() => {
    getEngagements()
      .then(setItems)
      .catch((e) => setError(e instanceof Error ? e.message : "Unable to load engagements"))
      .finally(() => setLoading(false));
  }, []);
  return (
    <Layout>
      <div className="breadcrumb">Engagements</div>
      <div className="page-header">
        <h1>{user?.role === "assessor" ? "My engagements" : "Engagements"}</h1>
        <p>PCI DSS assessment engagements</p>
      </div>
      {error && <div className="alert alert-danger">{error}</div>}
      {user?.role === "lead_assessor" && (
        <EngagementCreatePanel
          onCreated={(item) => navigate(`/engagements/${item.id}`)}
          onError={setError}
        />
      )}
      {loading ? <p>Loading engagements...</p> : <EngagementTable items={items} />}
    </Layout>
  );
}

function PlannedStatus({ id }: { id: number }) {
  const [label, setLabel] = useState("Loading…");
  useEffect(() => {
    let active = true;
    getProgress(id)
      .then((progress) => {
        if (active) setLabel(hasAssessmentActivity(progress) ? "In progress" : "Planned");
      })
      .catch(() => {
        if (active) setLabel("Unavailable");
      });
    return () => { active = false; };
  }, [id]);

  const style = label === "In progress" ? "status-active" : "status-planned";
  return <span className={`status ${style}`}>{label}</span>;
}

function EngagementTable({ items }: { items: Engagement[] }) {
  return (
    <section className="panel">
      <div className="panel-heading">Your engagements</div>
      <div className="panel-body">
        {items.length === 0 ? (
          <p>There are no engagements to display.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Client</th>
                <th>Lead</th>
                <th>Period</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={item.id}>
                  <td>
                    <Link to={`/engagements/${item.id}`}>{item.client_name}</Link>
                  </td>
                  <td>{item.created_by_name ?? "not recorded"}</td>
                  <td>
                    {item.start_date} - {item.end_date}
                  </td>
                  <td>
                    {item.status === "planned" ? (
                      <PlannedStatus id={item.id} />
                    ) : (
                      <span className={`status status-${item.status}`}>{item.status}</span>
                    )}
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
