import type { MyWorkpaper } from "../api/workpapers";

export function MyWorkpapersPanel({ items }: { items: MyWorkpaper[] }) {
  return (
    <section className="panel">
      <div className="panel-heading">My workpapers</div>
      <div className="panel-body">
        {items.length === 0 ? (
          <p>No criteria are assigned to you.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Criterion</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={item.criterion_id}>
                  <td>
                    <strong>{item.requirement_id}</strong> {item.title}
                  </td>
                  <td>
                    <span className="status status-workpaper">{item.status}</span>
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
