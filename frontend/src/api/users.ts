import { apiRequest } from './client'

export type SystemRole = 'admin' | 'lead_assessor' | 'assessor'

export type ManagedUser = {
  id: number
  email: string
  full_name: string
  role: SystemRole
  is_active: boolean
  created_at: string
}

export type UserCreate = {
  email: string
  full_name: string
  password: string
  role: SystemRole
}

export const getUsers = (includeInactive = false) => apiRequest<ManagedUser[]>(
  includeInactive ? '/api/users?include_inactive=true' : '/api/users',
)

export const createUser = (body: UserCreate) => apiRequest<ManagedUser>('/api/users', {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
})

export const updateUser = (id: number, body: { role?: SystemRole; is_active?: boolean }) =>
  apiRequest<ManagedUser>(`/api/users/${id}`, {
    method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
