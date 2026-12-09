import { Navigate, Outlet } from "react-router-dom";

import type { SystemRole } from "../api/users";
import { useAuth } from "./AuthContext";

export function RoleRoute({ allowedRoles }: { allowedRoles: SystemRole[] }) {
  const { user } = useAuth();
  if (!user) return <Navigate to="/login" replace />;
  if (allowedRoles.includes(user.role as SystemRole)) return <Outlet />;
  return <Navigate to={user.role === "admin" ? "/users" : "/"} replace />;
}
