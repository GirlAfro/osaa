import { useState } from "react";

import {
  resetUserPassword,
  unlockUser,
  type ManagedUser,
  type SystemRole,
  updateUser,
  type UserOneTime,
} from "../api/users";

type Props = {
  users: ManagedUser[];
  currentUserId: number;
  onUpdated: () => Promise<void>;
  onError: (message: string) => void;
  onSuccess: (message: string) => void;
  onOneTime: (value: UserOneTime) => void;
};

export function UserTable({
  users,
  currentUserId,
  onUpdated,
  onError,
  onSuccess,
  onOneTime,
}: Props) {
  const [confirm, setConfirm] = useState<{ id: number; action: "reset" | "unlock" } | null>(null);

  async function update(id: number, body: { role?: SystemRole; is_active?: boolean }) {
    onError("");
    onSuccess("");
    try {
      await updateUser(id, body);
      onSuccess("User updated");
      await onUpdated();
    } catch (error) {
      onError(error instanceof Error ? error.message : "Unable to update user");
    }
  }

  async function confirmAction() {
    if (!confirm) return;
    const { id, action } = confirm;
    setConfirm(null);
    onError("");
    try {
      if (action === "reset") {
        onOneTime(await resetUserPassword(id));
        onSuccess("Password reset");
      } else {
        await unlockUser(id);
        onSuccess("User unlocked");
      }
      await onUpdated();
    } catch (error) {
      onError(error instanceof Error ? error.message : "Unable to update user");
    }
  }

  if (users.length === 0)
    return (
      <section className="panel">
        <div className="panel-body">
          <p>There are no users to display.</p>
        </div>
      </section>
    );
  return (
    <section className="panel users-table">
      <div className="panel-heading">All users</div>
      <div className="panel-body">
        <table>
          <thead>
            <tr>
              <th>Full name</th>
              <th>Email</th>
              <th>Role</th>
              <th>Status</th>
              <th>Last login</th>
              <th>Created</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {users.map((user) => (
              <UserRow
                key={user.id}
                user={user}
                ownRow={user.id === currentUserId}
                onUpdate={update}
                onConfirm={setConfirm}
              />
            ))}
          </tbody>
        </table>
      </div>
      {confirm && (
        <div className="confirm-box">
          <p>
            {confirm.action === "reset"
              ? "Reset this user’s password? A new one-time password will be shown once."
              : "Unlock this user account?"}
          </p>
          <button
            className="btn btn-danger btn-small"
            type="button"
            onClick={() => void confirmAction()}
          >
            Confirm
          </button>{" "}
          <button className="btn btn-small" type="button" onClick={() => setConfirm(null)}>
            Cancel
          </button>
        </div>
      )}
    </section>
  );
}

function UserRow({
  user,
  ownRow,
  onUpdate,
  onConfirm,
}: {
  user: ManagedUser;
  ownRow: boolean;
  onUpdate: (id: number, body: { role?: SystemRole; is_active?: boolean }) => void;
  onConfirm: (value: { id: number; action: "reset" | "unlock" }) => void;
}) {
  return (
    <tr>
      <td>{user.full_name}</td>
      <td>{user.email}</td>
      <td>
        <select
          disabled={ownRow}
          value={user.role}
          onChange={(event) => onUpdate(user.id, { role: event.target.value as SystemRole })}
        >
          <option value="admin">Admin</option>
          <option value="lead_assessor">Lead assessor</option>
          <option value="assessor">Assessor</option>
        </select>
      </td>
      <td>
        <StatusBadges user={user} />
      </td>
      <td>{user.last_login_at ? new Date(user.last_login_at).toLocaleString() : "Never"}</td>
      <td>{new Date(user.created_at).toLocaleDateString()}</td>
      <td>
        <button
          className={user.is_active ? "btn btn-danger btn-small" : "btn btn-small"}
          disabled={ownRow}
          type="button"
          onClick={() => onUpdate(user.id, { is_active: !user.is_active })}
        >
          {user.is_active ? "Deactivate" : "Reactivate"}
        </button>{" "}
        <button
          className="btn btn-small"
          type="button"
          onClick={() => onConfirm({ id: user.id, action: "reset" })}
        >
          Reset password
        </button>
        {user.is_locked && (
          <button
            className="btn btn-small"
            type="button"
            onClick={() => onConfirm({ id: user.id, action: "unlock" })}
          >
            Unlock
          </button>
        )}
      </td>
    </tr>
  );
}

function StatusBadges({ user }: { user: ManagedUser }) {
  return (
    <>
      {!user.is_active && <span className="status status-inactive">Inactive</span>}
      {user.is_active && !user.is_locked && <span className="status status-active">Active</span>}
      {user.is_locked && <span className="status status-inactive">Locked</span>}
      {user.must_change_password && (
        <span className="status status-inactive">Password change required</span>
      )}
    </>
  );
}
