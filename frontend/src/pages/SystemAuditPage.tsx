import { Layout } from "../components/Layout";
import { AuditPanel } from "../components/AuditPanel";

export function SystemAuditPage() {
  return (
    <Layout>
      <div className="breadcrumb">System audit</div>
      <div className="page-header">
        <h1>System audit</h1>
        <p>Administrative activity outside engagement data</p>
      </div>
      <AuditPanel />
    </Layout>
  );
}
