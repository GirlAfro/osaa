import { type ManagedUser, type SystemRole, updateUser } from '../api/users'

type Props = { users: ManagedUser[]; currentUserId: number; onUpdated: () => Promise<void>; onError: (message: string) => void; onSuccess: (message: string) => void }

export function UserTable({ users, currentUserId, onUpdated, onError, onSuccess }: Props) {
  async function update(id: number, body: { role?: SystemRole; is_active?: boolean }) {
    onError(''); onSuccess('')
    try { await updateUser(id, body); onSuccess('User updated'); await onUpdated() }
    catch (error) { onError(error instanceof Error ? error.message : 'Unable to update user') }
  }
  if (users.length === 0) return <section className="panel"><div className="panel-body"><p>There are no users to display.</p></div></section>
  return <section className="panel users-table"><div className="panel-heading">All users</div><div className="panel-body"><table><thead><tr><th>Full name</th><th>Email</th><th>Role</th><th>Status</th><th>Created</th><th>Actions</th></tr></thead><tbody>
    {users.map(user => { const ownRow = user.id === currentUserId; return <tr key={user.id}><td>{user.full_name}</td><td>{user.email}</td><td><select disabled={ownRow} value={user.role} onChange={e => void update(user.id, { role: e.target.value as SystemRole })}><option value="admin">Admin</option><option value="lead_assessor">Lead assessor</option><option value="assessor">Assessor</option></select></td><td><span className={`status ${user.is_active ? 'status-active' : 'status-inactive'}`}>{user.is_active ? 'Active' : 'Inactive'}</span></td><td>{new Date(user.created_at).toLocaleDateString()}</td><td><button className={user.is_active ? 'btn btn-danger btn-small' : 'btn btn-small'} disabled={ownRow} type="button" onClick={() => void update(user.id, { is_active: !user.is_active })}>{user.is_active ? 'Deactivate' : 'Reactivate'}</button></td></tr> })}
  </tbody></table></div></section>
}
