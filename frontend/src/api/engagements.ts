import { apiRequest } from './client'

export type Engagement = {
  id: number; client_name: string; location: string; purpose: string; scope: string
  start_date: string; end_date: string; ai_consent: boolean; ai_consent_date: string | null
  status: string; created_by: number; created_by_user_id: number | null; created_by_name: string | null; created_at: string; my_role: 'lead' | 'assessor' | null
}
export type Criterion = { id: number; requirement_id: string; title: string; requirement_text: string | null; standard_version: string; assessment_question: string; testing_procedures: Array<{ ref: string; text: string }> | null; principal: string | null; principal_title: string | null; section: string | null; section_title: string | null }
export type Member = { id: number; engagement_id: number; user_id: number; role: 'lead' | 'assessor'; full_name: string; email: string }
export type Consent = { id: number; engagement_id: number; consent_date: string; given_by_name: string; given_by_role: string; scope_of_ai_use: string; withdrawn: boolean; recorded_by: number; recorded_at: string }
export type LeadAssessor = { id: number; full_name: string; email: string; role: 'lead_assessor' }
export type EngagementCreateConfirmation = { id: number; name: string; lead_user_id: number; lead_name: string }

export const getEngagements = () => apiRequest<Engagement[]>('/api/engagements')
export const getEngagement = (id: number) => apiRequest<Engagement>(`/api/engagements/${id}`)
export const getMembers = (id: number) => apiRequest<Member[]>(`/api/engagements/${id}/members`)
export const getScope = (id: number) => apiRequest<Criterion[]>(`/api/engagements/${id}/scope`)
export const getCriteria = () => apiRequest<Criterion[]>('/api/criteria')
export const getConsent = (id: number) => apiRequest<Consent[]>(`/api/engagements/${id}/ai-consent`)
export const getUsers = () => apiRequest<Array<{ id: number; email: string; full_name: string; role: string }>>('/api/users')
export const getLeadAssessors = () => apiRequest<LeadAssessor[]>('/api/users?role=lead_assessor')

export const createEngagement = (body: object) => apiRequest<Engagement | EngagementCreateConfirmation>('/api/engagements', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
export const addMember = (id: number, body: object) => apiRequest<Member>(`/api/engagements/${id}/members`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
export const changeMember = (id: number, userId: number, role: string) => apiRequest<Member>(`/api/engagements/${id}/members/${userId}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ engagement_role: role }) })
export const removeMember = (id: number, userId: number) => apiRequest<void>(`/api/engagements/${id}/members/${userId}`, { method: 'DELETE' })
export const saveScope = (id: number, criterion_ids: number[]) => apiRequest<Criterion[]>(`/api/engagements/${id}/scope`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ criterion_ids }) })
export const recordConsent = (id: number, body: object) => apiRequest<Consent>(`/api/engagements/${id}/ai-consent`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
