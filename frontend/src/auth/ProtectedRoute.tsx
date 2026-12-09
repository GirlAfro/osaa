import { Navigate, Outlet, useLocation } from "react-router-dom";

import { useAuth } from "./AuthContext";

export function ProtectedRoute() {
  const { user, mustChangePassword } = useAuth();
  const location = useLocation();
  if (mustChangePassword && location.pathname !== "/change-password")
    return <Navigate to="/change-password" replace />;
  return user || mustChangePassword ? (
    <Outlet />
  ) : (
    <Navigate to="/login" replace state={{ from: location }} />
  );
}
