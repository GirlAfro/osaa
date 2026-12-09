import { useState, type FormEvent } from "react";

import { createEngagement, type Engagement, type EngagementCreate } from "../api/engagements";

const emptyForm: EngagementCreate = {
  client_name: "",
  location: "",
  purpose: "",
  scope: "",
  start_date: "",
  end_date: "",
  ai_consent: false,
};

export function EngagementCreatePanel({
  onCreated,
  onError,
}: {
  onCreated: (item: Engagement) => void;
  onError: (message: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState(emptyForm);
  const [saving, setSaving] = useState(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    onError("");
    if (form.end_date < form.start_date) {
      onError("End date must be on or after the start date");
      return;
    }
    setSaving(true);
    try {
      onCreated(await createEngagement(form));
    } catch (error) {
      onError(error instanceof Error ? error.message : "Unable to create engagement");
    } finally {
      setSaving(false);
    }
  }
  if (!open)
    return (
      <button className="btn btn-primary" type="button" onClick={() => setOpen(true)}>
        New engagement
      </button>
    );
  return (
    <section className="panel">
      <div className="panel-heading">New engagement</div>
      <div className="panel-body">
        <form onSubmit={submit} className="form-grid">
          <label>
            Client name
            <input
              required
              value={form.client_name}
              onChange={(e) => setForm({ ...form, client_name: e.target.value })}
            />
          </label>
          <label>
            Location
            <input
              required
              value={form.location}
              onChange={(e) => setForm({ ...form, location: e.target.value })}
            />
          </label>
          <label>
            Purpose
            <textarea
              required
              value={form.purpose}
              onChange={(e) => setForm({ ...form, purpose: e.target.value })}
            />
          </label>
          <label>
            Scope
            <textarea
              required
              value={form.scope}
              onChange={(e) => setForm({ ...form, scope: e.target.value })}
            />
          </label>
          <label>
            Start date
            <input
              required
              type="date"
              value={form.start_date}
              onChange={(e) => setForm({ ...form, start_date: e.target.value })}
            />
          </label>
          <label>
            End date
            <input
              required
              type="date"
              value={form.end_date}
              onChange={(e) => setForm({ ...form, end_date: e.target.value })}
            />
          </label>
          <div>
            <button className="btn btn-primary" type="submit" disabled={saving}>
              {saving ? "Creating..." : "Create engagement"}
            </button>{" "}
            <button className="btn" type="button" onClick={() => setOpen(false)} disabled={saving}>
              Cancel
            </button>
          </div>
        </form>
      </div>
    </section>
  );
}
