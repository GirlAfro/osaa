import type { ReactNode } from "react";
import { useNavigate } from "react-router-dom";

import { useAuth } from "../auth/AuthContext";
import { Navbar } from "./Navbar";

export function Layout({ children }: { children: ReactNode }) {
  const { user, mustChangePassword, logout } = useAuth();
  const navigate = useNavigate();

  async function signOut() {
    await logout();
    navigate("/login", { replace: true });
  }

  return (
    <div className="portal">
      <Navbar user={user} mustChangePassword={mustChangePassword} onSignOut={signOut} />
      <main>
        <div className="container">{children}</div>
      </main>
    </div>
  );
}
