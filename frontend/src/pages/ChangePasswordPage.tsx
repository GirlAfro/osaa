import { useState, type FormEvent } from "react";

import { useAuth } from "../auth/AuthContext";
import { Layout } from "../components/Layout";

export function ChangePasswordPage() {
  const { changePassword, mustChangePassword } = useAuth();
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [saving, setSaving] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setSuccess("");
    if (newPassword !== confirmation) {
      setError("New password and confirmation do not match");
      return;
    }
    if (newPassword.length < 12 || !/[A-Za-z]/.test(newPassword) || !/\d/.test(newPassword)) {
      setError("Password must be at least 12 characters and contain a letter and a digit");
      return;
    }
    setSaving(true);
    try {
      await changePassword(currentPassword, newPassword);
      setCurrentPassword("");
      setNewPassword("");
      setConfirmation("");
      setSuccess("Password changed successfully. You can continue using OSAA.");
    } catch (value) {
      setError(value instanceof Error ? value.message : "Unable to change password");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Layout>
      <div className="breadcrumb">Account / Change password</div>
      <div className="page-header">
        <h1>Change password</h1>
        <p>Set a new password for your account.</p>
      </div>
      {mustChangePassword && (
        <div className="alert alert-info">You must set a new password before continuing.</div>
      )}
      {error && <div className="alert alert-danger">{error}</div>}
      {success && <div className="alert alert-success">{success}</div>}
      <section className="panel">
        <div className="panel-heading">Change password</div>
        <div className="panel-body">
          <form onSubmit={submit} className="form-grid">
            <label>
              Current password
              <input
                type="password"
                autoComplete="current-password"
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                required
              />
            </label>
            <label>
              New password
              <input
                type="password"
                autoComplete="new-password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                required
              />
              <span className="form-hint">
                At least 12 characters, at least one letter and one digit; not one of your last 4
                passwords.
              </span>
            </label>
            <label>
              Confirm new password
              <input
                type="password"
                autoComplete="new-password"
                value={confirmation}
                onChange={(e) => setConfirmation(e.target.value)}
                required
              />
            </label>
            <button className="btn btn-primary" type="submit" disabled={saving}>
              {saving ? "Changing..." : "Change password"}
            </button>
          </form>
        </div>
      </section>
    </Layout>
  );
}
