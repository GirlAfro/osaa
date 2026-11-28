import { FormEvent, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { createEngagement, getEngagements, type Engagement } from '../api/engagements'
import { useAuth } from '../auth/AuthContext'
import { Layout } from '../components/Layout'

type EngagementForm = { lead_user_id: string; client_name: string; location: string; purpose: string; scope: string; start_date: string; end_date: string }
const emptyForm = (leadUserId: number): EngagementForm => ({ lead_user_id: String(leadUserId), client_name: '', location: '', purpose: '', scope: '', start_date: '', end_date: '' })

export function EngagementsPage() {
  const { user } = useAuth(); const [items, setItems] = useState<Engagement[]>([]); const [loading, setLoading] = useState(true)
  const [error, setError] = useState(''); const [message, setMessage] = useState(''); const [form, setForm] = useState(() => emptyForm(user?.id ?? 0))
  async function load() { try { setItems(await getEngagements()) } catch (e) { setError(e instanceof Error ? e.message : 'Unable to load engagements') } finally { setLoading(false) } }
  useEffect(() => { void load() }, [])
  async function submit(event: FormEvent) { event.preventDefault(); setError(''); setMessage(''); if (form.end_date < form.start_date) { setError('End date cannot be before start date'); return } try { await createEngagement({ ...form, lead_user_id: Number(form.lead_user_id), ai_consent: false }); setMessage('Engagement created'); setForm(emptyForm(user?.id ?? 0)); await load() } catch (e) { setError(e instanceof Error ? e.message : 'Unable to create engagement') } }
  return <Layout><div className="breadcrumb">Engagements</div><div className="page-header"><h1>Engagements</h1><p>PCI DSS assessment engagements</p></div>{error && <div className="alert alert-danger">{error}</div>}{message && <div className="alert alert-success">{message}</div>}{loading ? <p>Loading engagements...</p> : <EngagementTable items={items} />}{user?.role === 'lead_assessor' && !loading && <NewEngagement form={form} setForm={setForm} submit={submit} userName={user.full_name} />}</Layout>
}

function EngagementTable({ items }: { items: Engagement[] }) { return <section className="panel"><div className="panel-heading">Your engagements</div><div className="panel-body">{items.length === 0 ? <p>There are no engagements to display.</p> : <table><thead><tr><th>Client</th><th>Period</th><th>My role</th><th>Status</th></tr></thead><tbody>{items.map(item => <tr key={item.id}><td><Link to={`/engagements/${item.id}`}>{item.client_name}</Link></td><td>{item.start_date} – {item.end_date}</td><td>{item.my_role ?? '—'}</td><td><span className={`status status-${item.status}`}>{item.status}</span></td></tr>)}</tbody></table>}</div></section> }

function NewEngagement({ form, setForm, submit, userName }: { form: EngagementForm; setForm: (form: EngagementForm) => void; submit: (event: FormEvent) => Promise<void>; userName: string }) { return <section className="panel"><div className="panel-heading">New engagement</div><div className="panel-body"><form onSubmit={submit} className="form-grid">{(['client_name', 'location', 'purpose', 'scope'] as const).map(field => <label key={field}>{field.replace('_', ' ')}<input required value={form[field]} onChange={e => setForm({ ...form, [field]: e.target.value })} /></label>)}<p className="form-hint">Lead assessor: {userName}</p><label>Start date<input required type="date" value={form.start_date} onChange={e => setForm({ ...form, start_date: e.target.value })} /></label><label>End date<input required type="date" value={form.end_date} onChange={e => setForm({ ...form, end_date: e.target.value })} /></label><button className="btn btn-primary" type="submit">Create engagement</button></form></div></section> }
