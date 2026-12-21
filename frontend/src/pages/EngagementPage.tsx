import { FormEvent, useEffect, useRef, useState } from "react";
import { useParams } from "react-router-dom";

import {
  addMember,
  changeMember,
  getConsent,
  getCriteria,
  getEngagement,
  getMembers,
  getProgress,
  hasAssessmentActivity,
  getScope,
  getUsers,
  recordConsent,
  removeMember,
  saveScope,
  type Consent,
  type Criterion,
  type Engagement,
  type EngagementProgress,
  type Member,
} from "../api/engagements";
import {
  getAssignments,
  getMyWorkpapers,
  saveAssignments,
  type Assignment,
  type MyWorkpaper,
} from "../api/workpapers";
import { AssignmentsPanel } from "../components/AssignmentsPanel";
import { EvidenceTab } from "../components/EvidenceTab";
import { Layout } from "../components/Layout";
import { WorkpapersTab, type WorkpaperPrefill } from "../components/WorkpapersTab";
import { AiTab } from "../components/AiTab";
import { ScopePanel } from "../components/ScopePanel";
import { useAuth } from "../auth/AuthContext";
import { EngagementProgress as ProgressStepper } from "../components/EngagementProgress";
import { ReportPanel } from "../components/ReportPanel";
import { WorkpaperReviewTab } from "../components/WorkpaperReviewTab";

const leadTabs = [
  "Overview",
  "AI consent",
  "Scope",
  "Assignments",
  "Evidence",
  "Workpapers",
  "Workpaper Review",
  "Report",
  "AI assistant",
];
const assessorTabs = ["Overview", "Workpapers", "Evidence", "AI assistant"];
const progressTab: Record<string, string> = {
  created: "Overview",
  consent: "AI consent",
  scope: "Scope",
  team: "Assignments",
  evidence: "Evidence",
  workpapers: "Workpapers",
  review: "Workpaper Review",
  report: "Report",
};

export function EngagementPage() {
  const { id } = useParams();
  return <EngagementDetails key={id} engagementId={Number(id)} />;
}

const requirementOrder = new Intl.Collator("en", { numeric: true });

function orderCriteria(rows: Criterion[]) {
  return [...rows].sort((a, b) => requirementOrder.compare(a.requirement_id, b.requirement_id));
}

function EngagementDetails({ engagementId }: { engagementId: number }) {
  const { user } = useAuth();
  const [scopedCriteria, setScopedCriteria] = useState<Criterion[]>([]);
  const [loadFailed, setLoadFailed] = useState(false);
  const request = useRef(0);
  const [engagement, setEngagement] = useState<Engagement | null>(null);
  const [progress, setProgress] = useState<EngagementProgress | null>(null);
  const [members, setMembers] = useState<Member[]>([]);
  const [criteria, setCriteria] = useState<Criterion[]>([]);
  const [consents, setConsents] = useState<Consent[]>([]);
  const [users, setUsers] = useState<
    Array<{ id: number; email: string; full_name: string; role: string }>
  >([]);
  const [assignments, setAssignments] = useState<Assignment[]>([]);
  const [workpapers, setWorkpapers] = useState<MyWorkpaper[]>([]);
  const [tab, setTab] = useState("Overview");
  const initialTabEngagement = useRef<number | null>(null);
  const [openWorkpaperId, setOpenWorkpaperId] = useState<number | null>(null);
  const [workpaperPrefill, setWorkpaperPrefill] = useState<WorkpaperPrefill | null>(null);
  const [evidenceFocusId, setEvidenceFocusId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [selected, setSelected] = useState<number[]>([]);
  const [memberForm, setMemberForm] = useState({ user_id: "", role: "assessor" });
  const [consentForm, setConsentForm] = useState({
    given_by_name: "",
    given_by_role: "",
    scope_of_ai_use: "",
  });
  async function load() {
    const current = ++request.current;
    try {
      const [item, flow, memberRows, scoped, catalogue, history, activeUsers, assigned, mine] =
        await Promise.all([
          getEngagement(engagementId),
          getProgress(engagementId),
          getMembers(engagementId),
          getScope(engagementId),
          getCriteria(),
          getConsent(engagementId),
          getUsers(),
          getAssignments(engagementId),
          getMyWorkpapers(engagementId),
        ]);
      if (current !== request.current) return;
      setLoadFailed(false);
      setEngagement(item);
      setProgress(flow);
      if (initialTabEngagement.current !== engagementId) {
        setTab(
          user?.role === "assessor"
            ? "Workpapers"
            : (progressTab[flow.current_step] ?? "Overview"),
        );
        initialTabEngagement.current = engagementId;
      }
      setMembers(memberRows);
      setSelected(scoped.map((c) => c.id));
      setScopedCriteria(orderCriteria(scoped));
      setCriteria(orderCriteria(catalogue));
      setConsents(history);
      setUsers(activeUsers);
      const savedIds = new Set(scoped.map((item) => item.id));
      setAssignments(assigned.filter((item) => savedIds.has(item.criterion_id)));
      setWorkpapers(mine.filter((item) => savedIds.has(item.criterion_id)));
    } catch (e) {
      if (current !== request.current) return;
      setLoadFailed(true);
      setError((e as Error).message);
    } finally {
      if (current === request.current) setLoading(false);
    }
  }
  useEffect(() => {
    if (Number.isFinite(engagementId)) void load();
  }, [engagementId]);
  async function action(fn: () => Promise<unknown>, success = "") {
    setError("");
    setMessage("");
    try {
      await fn();
      if (success) setMessage(success);
      await load();
    } catch (e) {
      setError((e as Error).message);
    }
  }
  if (loading)
    return (
      <Layout>
        <p>Loading engagement...</p>
      </Layout>
    );
  if (loadFailed)
    return (
      <Layout>
        <div className="alert alert-danger">{error}</div>
        <button type="button" onClick={() => { setLoading(true); setError(""); void load(); }}>
          Retry loading engagement and scope
        </button>
      </Layout>
    );
  if (!engagement)
    return (
      <Layout>
        <p>Engagement not found.</p>
      </Layout>
    );
  const lead = engagement.my_role === "lead";
  const latestConsent = consents[0];
  const aiConsentActive = Boolean(latestConsent && !latestConsent.withdrawn);
  const consentLabel = !latestConsent ? "Not recorded" : latestConsent.withdrawn ? "Withdrawn" : "Recorded";
  // FR-05: saved scope and approved evidence indicate work even before submission.
  const assessmentStarted = scopedCriteria.length > 0 || hasAssessmentActivity(progress);
  const statusLabel = engagement.status === "planned"
    ? (assessmentStarted ? "In progress" : "Planned")
    : engagement.status;
  async function persistScope() {
    setLoading(true);
    request.current++;
    try {
      await saveScope(engagementId, selected);
      setOpenWorkpaperId(null);
      setWorkpaperPrefill(null);
    } catch (e) {
      setLoading(false);
      throw e;
    }
  }
  const tabs = lead ? leadTabs : assessorTabs;
  async function submitMember(event: FormEvent) {
    event.preventDefault();
    await action(() =>
      addMember(engagementId, { user_id: Number(memberForm.user_id), role: memberForm.role }),
    );
  }
  async function submitConsent(event: FormEvent) {
    event.preventDefault();
    await action(() =>
      recordConsent(engagementId, { ...consentForm, consent_date: new Date().toISOString() }),
    );
  }
  return (
    <Layout>
      <div className="breadcrumb">Engagements / {engagement.client_name}</div>
      <div className="page-header">
        <h1>{engagement.client_name}</h1>
        <p>
          {engagement.start_date} - {engagement.end_date}
        </p>
      </div>
      {lead && progress && (
        <ProgressStepper
          progress={progress}
          onStep={(key) => setTab(progressTab[key] ?? "Overview")}
        />
      )}
      {error && <div className="alert alert-danger">{error}</div>}
      {message && <div className="alert alert-success">{message}</div>}
      <nav className="engagement-menu" aria-label="Assessment">
        <h2>Assessment</h2>
        <ul className="tabs">
          {tabs.map((name) => (
            <li key={name} className={tab === name ? "active" : ""}>
              <button type="button" aria-current={tab === name ? "page" : undefined}
                onClick={() => setTab(name)}>
                {name}
              </button>
            </li>
          ))}
        </ul>
      </nav>
      <div className="engagement-content">
        <h2 className="section-title">{tab}</h2>
      {tab === "Overview" && (
        <>
          <section className="stat-grid">
            {[
              ["Status", statusLabel],
              ["My role", engagement.my_role === "lead" ? "Lead" : engagement.my_role === "assessor" ? "Assessor" : "Not a member"],
              ["Opened by", engagement.created_by_name ?? "not recorded"],
              ["Created", new Date(engagement.created_at).toLocaleDateString()],
              ["AI consent", consentLabel],
            ].map(([label, value]) => (
              <div className="panel stat-box" key={label}>
                <div className="panel-heading">{label}</div>
                <div className="panel-body">{value}</div>
              </div>
            ))}
          </section>
          <Team
            members={members}
            users={users}
            lead={lead}
            form={memberForm}
            setForm={setMemberForm}
            submit={submitMember}
            action={action}
            id={engagementId}
          />
        </>
      )}
      {tab === "Assignments" && (
        <AssignmentsPanel
          criteria={scopedCriteria}
          members={members}
          assignments={assignments}
          editable={lead}
          onSave={(items) =>
            action(() => saveAssignments(engagementId, items), "Assignments saved")
          }
          onOpenWorkpaper={(criterionId) => {
            setWorkpaperPrefill(null);
            setOpenWorkpaperId(criterionId);
            setTab("Workpapers");
          }}
        />
      )}
      {tab === "Workpapers" && (
        <WorkpapersTab
          engagementId={engagementId}
          criteria={scopedCriteria}
          assignments={assignments}
          myWorkpapers={workpapers}
          members={members}
          userId={user?.id ?? 0}
          lead={lead}
          initialCriterionId={openWorkpaperId}
          prefill={workpaperPrefill}
          onOpened={() => {
            setOpenWorkpaperId(null);
            setWorkpaperPrefill(null);
          }}
          onProgressRefresh={load}
        />
      )}
      {tab === "Workpaper Review" && lead && (
        <WorkpaperReviewTab
          engagementId={engagementId}
          criteria={criteria}
          assignments={assignments}
          members={members}
          userId={user?.id ?? 0}
          onEvidence={(evidenceId) => {
            setEvidenceFocusId(evidenceId);
            setTab("Evidence");
          }}
        />
      )}
      {tab === "Scope" && (
        <ScopePanel
          criteria={criteria}
          selected={selected}
          lead={lead}
          onChange={setSelected}
          onSave={() => void action(persistScope, "Scope saved")}
        />
      )}
      {tab === "AI consent" && (
        <ConsentPanel
          latest={latestConsent}
          consents={consents}
          lead={lead}
          form={consentForm}
          setForm={setConsentForm}
          submit={submitConsent}
          withdraw={() =>
            void action(() =>
              recordConsent(engagementId, {
                consent_date: new Date().toISOString(),
                given_by_name: latestConsent?.given_by_name ?? "Lead assessor",
                given_by_role: latestConsent?.given_by_role ?? "Lead assessor",
                scope_of_ai_use: latestConsent?.scope_of_ai_use ?? "Assessment support",
                withdrawn: true,
              }),
            )
          }
        />
      )}
      {tab === "Evidence" && (
        <EvidenceTab
          engagementId={engagementId}
          criteria={scopedCriteria}
          members={members}
          currentUserId={user?.id ?? 0}
          canDecide={lead}
          initialEvidenceId={evidenceFocusId}
          onProgressRefresh={load}
        />
      )}
      {tab === "AI assistant" && (
        <AiTab
          engagementId={engagementId}
          criteria={scopedCriteria}
            currentUserId={user?.id ?? 0}
          consentActive={aiConsentActive}
          onEvidence={(evidenceId) => {
            setEvidenceFocusId(evidenceId);
            setTab("Evidence");
          }}
          onWorkpaper={(prefill) => {
            setWorkpaperPrefill(prefill);
            setOpenWorkpaperId(prefill.criterionId);
            setTab("Workpapers");
          }}
        />
      )}
      {tab === "Report" && <ReportPanel engagementId={engagementId} />}
      </div>
    </Layout>
  );
}

function Team({
  members,
  users,
  lead,
  form,
  setForm,
  submit,
  action,
  id,
}: {
  members: Member[];
  users: Array<{ id: number; email: string; full_name: string; role: string }>;
  lead: boolean;
  form: { user_id: string; role: string };
  setForm: (value: { user_id: string; role: string }) => void;
  submit: (event: FormEvent) => Promise<void>;
  action: (fn: () => Promise<unknown>, success?: string) => Promise<void>;
  id: number;
}) {
  return (
    <section className="panel">
      <div className="panel-heading">Team</div>
      <div className="panel-body">
        {members.length === 0 ? (
          <p>No members found.</p>
        ) : (
          <table className="team-table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Email</th>
                <th>Engagement role</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {members.map((member) => (
                <tr key={member.id}>
                  <td>{member.full_name}</td>
                  <td>{member.email}</td>
                  <td>
                    <select
                      disabled={!lead}
                      value={member.role}
                      onChange={(e) =>
                        void action(() => changeMember(id, member.user_id, e.target.value))
                      }
                    >
                      <option value="lead">Lead</option>
                      <option value="assessor">Assessor</option>
                    </select>
                  </td>
                  <td>
                    {lead && (
                      <button
                        className="btn btn-danger btn-small"
                        type="button"
                        onClick={() => void action(() => removeMember(id, member.user_id))}
                      >
                        Remove
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {lead && (
          <form onSubmit={submit} className="inline-form">
            <select
              required
              value={form.user_id}
              onChange={(e) => setForm({ ...form, user_id: e.target.value })}
            >
              <option value="">Select user</option>
              {users
                .filter(
                  (user) =>
                    user.role !== "admin" && !members.some((member) => member.user_id === user.id),
                )
                .map((user) => (
                  <option key={user.id} value={user.id}>
                    {user.full_name} ({user.email})
                  </option>
                ))}
            </select>
            <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
              <option value="assessor">Assessor</option>
              <option value="lead">Lead</option>
            </select>
            <button className="btn btn-primary" type="submit">
              Add member
            </button>
          </form>
        )}
      </div>
    </section>
  );
}

function ConsentPanel({
  latest,
  consents,
  lead,
  form,
  setForm,
  submit,
  withdraw,
}: {
  latest: Consent | undefined;
  consents: Consent[];
  lead: boolean;
  form: { given_by_name: string; given_by_role: string; scope_of_ai_use: string };
  setForm: (value: {
    given_by_name: string;
    given_by_role: string;
    scope_of_ai_use: string;
  }) => void;
  submit: (event: FormEvent) => Promise<void>;
  withdraw: () => void;
}) {
  return (
    <section className="panel">
      <div className="panel-heading">AI consent</div>
      <div className="panel-body">
        {!latest || latest.withdrawn ? (
          <div className="alert alert-warning">
            AI analysis is blocked until consent is recorded.
          </div>
        ) : (
          <div className="alert alert-success">Consent is recorded.</div>
        )}
        {consents.length === 0 ? (
          <p>No consent history.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Date</th>
                <th>Given by</th>
                <th>Role</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {consents.map((c) => (
                <tr key={c.id}>
                  <td>{c.consent_date}</td>
                  <td>{c.given_by_name}</td>
                  <td>{c.given_by_role}</td>
                  <td>{c.withdrawn ? "Withdrawn" : "Active"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {lead && (
          <>
            <form onSubmit={submit} className="form-grid">
              <label>
                Given by name
                <input
                  required
                  value={form.given_by_name}
                  onChange={(e) => setForm({ ...form, given_by_name: e.target.value })}
                />
              </label>
              <label>
                Given by role
                <input
                  required
                  value={form.given_by_role}
                  onChange={(e) => setForm({ ...form, given_by_role: e.target.value })}
                />
              </label>
              <label>
                Scope of AI use
                <input
                  required
                  value={form.scope_of_ai_use}
                  onChange={(e) => setForm({ ...form, scope_of_ai_use: e.target.value })}
                />
              </label>
              <button className="btn btn-primary" type="submit">
                Record consent
              </button>
            </form>
            <button className="btn btn-danger" type="button" onClick={withdraw}>
              Withdraw consent
            </button>
          </>
        )}
      </div>
    </section>
  );
}
