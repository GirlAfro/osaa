import { Layout } from "../components/Layout";

export function HomePage() {
  return (
    <Layout>
      <div className="breadcrumb">Engagements</div>
      <div className="page-header">
        <h1>Engagements</h1>
        <p>PCI DSS assessment engagements</p>
      </div>
      <section className="panel">
        <div className="panel-heading">Engagement workspace</div>
        <div className="panel-body">
          <p>Engagement management will be available here.</p>
        </div>
      </section>
    </Layout>
  );
}
