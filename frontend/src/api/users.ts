import { apiRequest } from "./client";

export type SystemRole = "admin" | "lead_assessor" | "assessor";

export type ManagedUser = {
  id: number;
  email: string;
  full_name: string;
  role: SystemRole;
  is_active: boolean;
  created_at: string;
  is_locked: boolean;
  must_change_password: boolean;
  last_login_at: string | null;
};

export type UserCreate = {
  email: string;
  full_name: string;
  role: SystemRole;
};

export type UserOneTime = ManagedUser & { one_time_password: string };

export const getUsers = (includeInactive = false) =>
  apiRequest<ManagedUser[]>(includeInactive ? "/api/users?include_inactive=true" : "/api/users");

export const createUser = (body: UserCreate) =>
  apiRequest<UserOneTime>("/api/users", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

export const resetUserPassword = (id: number) =>
  apiRequest<UserOneTime>(`/api/users/${id}/reset-password`, { method: "POST" });
export const unlockUser = (id: number) =>
  apiRequest<ManagedUser>(`/api/users/${id}/unlock`, { method: "POST" });

export const updateUser = (id: number, body: { role?: SystemRole; is_active?: boolean }) =>
  apiRequest<ManagedUser>(`/api/users/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
