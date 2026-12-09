import { FormEvent, useState } from "react";

import { createUser, type SystemRole, type UserOneTime } from "../api/users";

type Props = {
  onSaved: () => Promise<void>;
  onError: (message: string) => void;
  onSuccess: (message: string) => void;
  onOneTime: (value: UserOneTime) => void;
};
const emptyForm = { full_name: "", email: "", role: "assessor" as SystemRole };

export function UserCreatePanel({ onSaved, onError, onSuccess, onOneTime }: Props) {
  const [form, setForm] = useState(emptyForm);
  async function submit(event: FormEvent) {
    event.preventDefault();
    onError("");
    onSuccess("");
    try {
      const result = await createUser(form);
      setForm(emptyForm);
      onOneTime(result);
      onSuccess("User created");
      await onSaved();
    } catch (error) {
      onError(error instanceof Error ? error.message : "Unable to create user");
    }
  }
  return (
    <section className="panel">
      <div className="panel-heading">New user</div>
      <div className="panel-body">
        <form onSubmit={submit} className="form-grid">
          <label>
            Full name
            <input
              required
              value={form.full_name}
              onChange={(e) => setForm({ ...form, full_name: e.target.value })}
            />
          </label>
          <label>
            Email
            <input
              required
              type="email"
              value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })}
            />
          </label>
          <label>
            Role
            <select
              value={form.role}
              onChange={(e) => setForm({ ...form, role: e.target.value as SystemRole })}
            >
              <option value="admin">Admin</option>
              <option value="lead_assessor">Lead assessor</option>
              <option value="assessor">Assessor</option>
            </select>
          </label>
          <button className="btn btn-primary" type="submit">
            Create user
          </button>
        </form>
      </div>
    </section>
  );
}
