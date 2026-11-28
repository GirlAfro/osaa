import { useEffect, useState } from 'react'

import { getUsers, type ManagedUser } from '../api/users'
import { useAuth } from '../auth/AuthContext'
import { Layout } from '../components/Layout'
import { UserCreatePanel } from '../components/UserCreatePanel'
import { UserTable } from '../components/UserTable'

export function UsersPage() {
  const { user } = useAuth()
  const [users, setUsers] = useState<ManagedUser[]>([])
  const [loading, setLoading] = useState(true); const [error, setError] = useState(''); const [message, setMessage] = useState('')
  async function load() { try { setUsers(await getUsers(true)) } catch (e) { setError(e instanceof Error ? e.message : 'Unable to load users') } finally { setLoading(false) } }
  useEffect(() => { void load() }, [])
  const showError = (value: string) => setError(value); const showSuccess = (value: string) => setMessage(value)
  return <Layout><div className="breadcrumb">Users</div><div className="page-header"><h1>Users</h1><p>Manage system users and access</p></div>
    {error && <div className="alert alert-danger">{error}</div>}{message && <div className="alert alert-success">{message}</div>}
    {loading ? <p>Loading users...</p> : <><UserCreatePanel onSaved={load} onError={showError} onSuccess={showSuccess} /><UserTable users={users} currentUserId={user?.id ?? 0} onUpdated={load} onError={showError} onSuccess={showSuccess} /></>}
  </Layout>
}
