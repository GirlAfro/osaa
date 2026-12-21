import { useEffect, useState } from "react";
import { getPrintableReport, getReport, type Report } from "../api/reports";

export function ReportPanel({ engagementId }: { engagementId: number }) {
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [printing, setPrinting] = useState(false);
  useEffect(() => {
    getReport(engagementId)
      .then(setReport)
      .catch((e) => setError(e instanceof Error ? e.message : "Unable to load report"))
      .finally(() => setLoading(false));
  }, [engagementId]);
  async function printReport() {
    const target = window.open("", "_blank");
    if (!target) {
      setError("Allow pop-ups to print the report.");
      return;
    }
    setPrinting(true);
    try {
      target.document.write(await getPrintableReport(engagementId));
      target.document.close();
      target.onload = () => target.print();
    } catch (e) {
      target.close();
      setError(e instanceof Error ? e.message : "Unable to prepare printable report");
    } finally {
      setPrinting(false);
    }
  }
  if (loading)
    return (
      <section className="panel">
        <div className="panel-body">Loading report...</div>
      </section>
    );
  if (error || !report)
    return (
      <section className="panel">
        <div className="panel-body">
          <div className="alert alert-danger">{error || "Report unavailable."}</div>
        </div>
      </section>
    );
  const countKeys = ["IN_PLACE", "NOT_IN_PLACE", "NOT_APPLICABLE", "NOT_TESTED"];
  return (
    <section className="report-panel">
      <div className="panel report-header">
        <div className="panel-heading">ROC report</div>
        <div className="panel-body">
          {report.open_requirement_count > 0 && (
            <div className="alert alert-warning">
              Report incomplete: {report.open_requirement_count} open{" "}
              {report.open_requirement_count === 1 ? "requirement" : "requirements"}.
            </div>
          )}
          {report.warnings.length > 0 && (
            <div className="alert alert-warning">
              <strong>Reporting warnings</strong>
              <ul>
                {report.warnings.map((warning) => <li key={warning}>{warning}</li>)}
              </ul>
            </div>
          )}
          <p>
            <strong>Engagement:</strong> {report.engagement.name}
          </p>
          <p>
            <strong>Assessment type:</strong> {report.assessment_type}
          </p>
          <p>
            <strong>Completion:</strong> {report.completion_status}
          </p>
          <p>
            <strong>Overall result:</strong>{" "}
            <span className="status status-report">{report.overall_result}</span>
          </p>
          <p>
            <strong>Counts:</strong>{" "}
            {countKeys.map((key) => `${key}: ${report.counts[key] ?? 0}`).join(" · ")}
          </p>
          <button
            className="btn btn-primary"
            type="button"
            disabled={printing}
            onClick={() => void printReport()}
          >
            {printing ? "Preparing..." : "Print / Save as PDF"}
          </button>
        </div>
      </div>
      <Summary report={report} />
      <ApprovedFindings report={report} />
      <OpenRequirements report={report} />
      <NotApplicable report={report} />
      <EvidenceRegister report={report} />
      <AiUse report={report} />
    </section>
  );
}

function Summary({ report }: { report: Report }) {
  return (
    <section className="panel">
      <div className="panel-heading">Summary by principal requirement</div>
      <div className="panel-body">
        <table>
          <thead>
            <tr>
              <th>Requirement</th>
              <th>Finding counts</th>
            </tr>
          </thead>
          <tbody>
            {report.summary_by_requirement.map((row) => (
              <tr key={String(row.principal_requirement)}>
                <td>{row.principal_requirement}</td>
                <td>
                  In place {row.IN_PLACE}; Not in place {row.NOT_IN_PLACE}; N/A {row.NOT_APPLICABLE}
                  ; Not tested {row.NOT_TESTED}; Missing {row.missing}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
function ApprovedFindings({ report }: { report: Report }) {
  return (
    <section className="panel">
      <div className="panel-heading">Approved findings</div>
      <div className="panel-body">
        {report.findings.length === 0 ? (
          <p>No approved findings.</p>
        ) : (
          report.findings.map((item) => (
            <article className="report-finding" key={item.criterion.code}>
              <h3>
                {item.criterion.code} — {item.result}
              </h3>
              <p>{item.narrative}</p>
              <p>
                <strong>Procedures:</strong>{" "}
                {item.procedures
                  .map(
                    (procedure) =>
                      `${procedure.procedure_ref}: ${procedure.response} (${procedure.evidence_references.join(", ")})`,
                  )
                  .join(" · ") || "None"}
              </p>
              <p>
                <strong>Reviewer:</strong> {item.approved_by?.name ?? "Not recorded"} ·{" "}
                <strong>Author:</strong> {item.assessor?.name ?? "Not recorded"}
              </p>
              <p>
                <strong>Approved version:</strong> {item.approved_version} ·{" "}
                <strong>Text source:</strong> {item.text_source}
              </p>
              <p>
                <strong>Justification:</strong> {item.justification ?? "Not recorded"}
              </p>
            </article>
          ))
        )}
      </div>
    </section>
  );
}
function OpenRequirements({ report }: { report: Report }) {
  return (
    <section className="panel">
      <div className="panel-heading">Open requirements ({report.open_requirement_count})</div>
      <div className="panel-body">
        {report.open_requirements.length === 0 ? (
          <p>None.</p>
        ) : (
          <ul>
            {report.open_requirements.map((item) => (
              <li key={item.criterion.code}>
                <strong>{item.criterion.code}</strong> — {item.status ?? "NOT_STARTED"} —{" "}
                {item.assignee?.name ?? "Unassigned"}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
function NotApplicable({ report }: { report: Report }) {
  return (
    <section className="panel">
      <div className="panel-heading">Not applicable</div>
      <div className="panel-body">
        {report.not_applicable.length === 0 ? (
          <p>None.</p>
        ) : (
          <ul>
            {report.not_applicable.map((item) => (
              <li key={item.criterion.code}>
                <strong>{item.criterion.code}</strong>: {item.justification}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
function EvidenceRegister({ report }: { report: Report }) {
  return (
    <section className="panel">
      <div className="panel-heading">Evidence register</div>
      <div className="panel-body">
        {report.evidence_register.length === 0 ? (
          <p>No referenced evidence.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Reference</th>
                <th>File</th>
                <th>Type</th>
                <th>SHA-256</th>
                <th>Approved by</th>
                <th>Procedures</th>
                <th>Criteria</th>
              </tr>
            </thead>
            <tbody>
              {report.evidence_register.map((item) => (
                <tr key={item.reference}>
                  <td>{item.reference}</td>
                  <td>{item.file_name}</td>
                  <td>{item.type}</td>
                  <td className="hash">{item.original_sha256 ?? "Not recorded"}</td>
                  <td>{item.sanitisation_approved_by?.name ?? "Not recorded"}</td>
                  <td>{item.procedures.join(", ") || "None"}</td>
                  <td>{item.criteria.join(", ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
}
function AiUse({ report }: { report: Report }) {
  return (
    <section className="panel">
      <div className="panel-heading">AI use</div>
      <div className="panel-body">
        <p>Consent active: {report.ai_use.consent_active ? "Yes" : "No"}</p>
        <p>Approved AI workpapers: {report.ai_use.approved_ai_finding_count}</p>
        <p>{report.ai_use.disclosure}</p>
        <p>
          <strong>{report.ai_use.label}</strong>
        </p>
      </div>
    </section>
  );
}
