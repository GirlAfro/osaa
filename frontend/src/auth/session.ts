import type { User } from "./types";

export const SESSION_KEY = "osaa.session";

export type Session = {
  accessToken: string;
  tokenType: string;
  user: User | null;
};

export function readSession(): Session | null {
  try {
    return JSON.parse(sessionStorage.getItem(SESSION_KEY) ?? "null") as Session | null;
  } catch {
    sessionStorage.removeItem(SESSION_KEY);
    return null;
  }
}

export function writeSession(session: Session): void {
  sessionStorage.setItem(SESSION_KEY, JSON.stringify(session));
}

export function removeSession(): void {
  sessionStorage.removeItem(SESSION_KEY);
}

export function updateSessionToken(accessToken: string): void {
  const session = readSession();
  if (session) writeSession({ ...session, accessToken });
}
