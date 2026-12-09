import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { apiRequest, clearSession } from "../api/client";
import { readSession, removeSession, writeSession, type Session } from "./session";
import type { User } from "./types";

type AuthContextValue = {
  user: User | null;
  mustChangePassword: boolean;
  loginMessage: string | null;
  login: (username: string, password: string) => Promise<User | null>;
  changePassword: (currentPassword: string, newPassword: string) => Promise<void>;
  logout: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(readSession);
  const [mustChangePassword, setMustChangePassword] = useState(() =>
    Boolean(readSession()?.accessToken && !readSession()?.user),
  );
  const [loginMessage, setLoginMessage] = useState<string | null>(null);
  useEffect(() => {
    const force = () => setMustChangePassword(true);
    const expired = () => {
      removeSession();
      setSession(null);
      setMustChangePassword(false);
      setLoginMessage("Your session expired after 15 minutes of inactivity. Please sign in again.");
    };
    window.addEventListener("auth:password-change-required", force);
    window.addEventListener("auth:session-expired", expired);
    return () => {
      window.removeEventListener("auth:password-change-required", force);
      window.removeEventListener("auth:session-expired", expired);
    };
  }, []);
  const value = useMemo<AuthContextValue>(
    () => ({
      user: session?.user ?? null,
      mustChangePassword,
      loginMessage,
      async login(username, password) {
        const form = new URLSearchParams({ username, password });
        const token = await apiRequest<{
          access_token: string;
          token_type: string;
          must_change_password: boolean;
        }>(
          "/api/auth/login",
          {
            method: "POST",
            headers: { "Content-Type": "application/x-www-form-urlencoded" },
            body: form,
          },
          null,
        );
        if (token.must_change_password) {
          const nextSession = {
            accessToken: token.access_token,
            tokenType: token.token_type,
            user: null,
          };
          writeSession(nextSession);
          setSession(nextSession);
          setMustChangePassword(true);
          setLoginMessage(null);
          return null;
        }
        const user = await apiRequest<User>("/api/auth/me", {}, token.access_token);
        const nextSession = { accessToken: token.access_token, tokenType: token.token_type, user };
        writeSession(nextSession);
        setSession(nextSession);
        setMustChangePassword(false);
        setLoginMessage(null);
        return user;
      },
      async changePassword(currentPassword, newPassword) {
        const token = await apiRequest<{
          access_token: string;
          token_type: string;
          must_change_password: boolean;
        }>("/api/auth/change-password", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
        });
        const user = await apiRequest<User>("/api/auth/me", {}, token.access_token);
        const nextSession = { accessToken: token.access_token, tokenType: token.token_type, user };
        writeSession(nextSession);
        setSession(nextSession);
        setMustChangePassword(false);
      },
      async logout() {
        try {
          await apiRequest("/api/auth/logout");
        } finally {
          clearSession();
          removeSession();
          setSession(null);
          setMustChangePassword(false);
        }
      },
    }),
    [session, mustChangePassword, loginMessage],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside AuthProvider");
  return context;
}
