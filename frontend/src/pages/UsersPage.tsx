import { useEffect, useState } from "react";

import { getUsers, type ManagedUser, type UserOneTime } from "../api/users";
import { useAuth } from "../auth/AuthContext";
import { Layout } from "../components/Layout";
import { UserCreatePanel } from "../components/UserCreatePanel";
import { UserTable } from "../components/UserTable";

export function UsersPage() {
  const { user } = useAuth();
  const [users, setUsers] = useState<ManagedUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [oneTime, setOneTime] = useState<UserOneTime | null>(null);
  async function load() {
    try {
      setUsers(await getUsers(true));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Unable to load users");
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => {
    void load();
  }, []);
  const showError = (value: string) => setError(value);
  const showSuccess = (value: string) => setMessage(value);
  return (
    <Layout>
      <div className="breadcrumb">Users</div>
      <div className="page-header">
        <h1>Users</h1>
        <p>Manage system users and access</p>
      </div>
      {error && <div className="alert alert-danger">{error}</div>}
      {message && <div className="alert alert-success">{message}</div>}
      {oneTime && (
        <section className="panel">
          <div className="panel-heading">One-time password</div>
          <div className="panel-body">
            <p>
              <strong>{oneTime.one_time_password}</strong>{" "}
              <button
                className="btn btn-small"
                type="button"
                onClick={() => void navigator.clipboard?.writeText(oneTime.one_time_password)}
              >
                Copy
              </button>
            </p>
            <p>Give this to the user. It is shown only once and must be changed at first login.</p>
            <button className="btn btn-small" type="button" onClick={() => setOneTime(null)}>
              Close
            </button>
          </div>
        </section>
      )}
      {loading ? (
        <p>Loading users...</p>
      ) : (
        <>
          <UserCreatePanel
            onSaved={load}
            onError={showError}
            onSuccess={showSuccess}
            onOneTime={setOneTime}
          />
          <UserTable
            users={users}
            currentUserId={user?.id ?? 0}
            onUpdated={load}
            onError={showError}
            onSuccess={showSuccess}
            onOneTime={setOneTime}
          />
        </>
      )}
    </Layout>
  );
}
