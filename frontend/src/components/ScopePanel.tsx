import { useMemo, useState } from "react";
import type { Criterion } from "../api/engagements";

type Props = {
  criteria: Criterion[];
  selected: number[];
  lead: boolean;
  onChange: (ids: number[]) => void;
  onSave: () => void;
};

export function ScopePanel({ criteria, selected, lead, onChange, onSave }: Props) {
  const [query, setQuery] = useState("");
  const groups = useMemo(() => {
    const filtered = criteria.filter((item) =>
      `${item.requirement_id} ${item.title}`.toLowerCase().includes(query.toLowerCase()),
    );
    return filtered.reduce<Record<string, { title: string; items: Criterion[] }>>(
      (result, item) => {
        const key = item.principal ?? "other";
        result[key] ??= { title: item.principal_title ?? "Other requirements", items: [] };
        result[key].items.push(item);
        return result;
      },
      {},
    );
  }, [criteria, query]);
  function setGroup(items: Criterion[], checked: boolean) {
    const ids = new Set(selected);
    items.forEach((item) => (checked ? ids.add(item.id) : ids.delete(item.id)));
    onChange([...ids]);
  }
  return (
    <section className="panel">
      <div className="panel-heading">Assessment scope</div>
      <div className="panel-body">
        <input
          placeholder="Search requirement ID or title"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
        <p className="form-hint">
          {selected.length} of {criteria.length} criteria selected.
        </p>
        {Object.entries(groups).sort(([a], [b]) => a.localeCompare(b, "en", { numeric: true })).map(([key, group]) => {
          const all = group.items.every((item) => selected.includes(item.id));
          return (
            <details key={key} open>
              <summary>
                <strong>{key}</strong> — {group.title} ({group.items.length})
              </summary>
              <p>
                <button
                  className="btn btn-small"
                  type="button"
                  disabled={!lead}
                  onClick={() => setGroup(group.items, true)}
                >
                  Select all in group
                </button>{" "}
                <button
                  className="btn btn-small"
                  type="button"
                  disabled={!lead}
                  onClick={() => setGroup(group.items, false)}
                >
                  Select none
                </button>
              </p>
              {group.items.map((item) => (
                <label className="check-row" key={item.id}>
                  <input
                    type="checkbox"
                    disabled={!lead}
                    checked={selected.includes(item.id)}
                    onChange={(event) => setGroup([item], event.target.checked)}
                  />
                  <span>
                    <strong>{item.requirement_id}</strong> {item.title}
                  </span>
                </label>
              ))}
              {all && <span className="form-hint">All in this group are selected.</span>}
            </details>
          );
        })}
        {criteria.length === 0 && <p>No criteria are available.</p>}
        {lead && (
          <button className="btn btn-primary" type="button" onClick={onSave}>
            Save scope
          </button>
        )}
      </div>
    </section>
  );
}
