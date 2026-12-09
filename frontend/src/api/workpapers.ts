import { apiRequest } from "./client";

export type Assignment = {
  criterion_id: number;
  requirement_id: string;
  title: string;
  assessor_user_id: number;
  assessor_name: string;
};

export type MyWorkpaper = {
  criterion_id: number;
  requirement_id: string;
  title: string;
  assessor_user_id: number;
  status: string;
};

export const getAssignments = (id: number) =>
  apiRequest<Assignment[]>(`/api/engagements/${id}/assignments`);
export const saveAssignments = (
  id: number,
  body: Array<{ criterion_id: number; assessor_user_id: number }>,
) =>
  apiRequest<Assignment[]>(`/api/engagements/${id}/assignments`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
export const getMyWorkpapers = (id: number) =>
  apiRequest<MyWorkpaper[]>(`/api/engagements/${id}/my-workpapers`);
