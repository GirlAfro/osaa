import { removeSession, updateSessionToken } from "../auth/session";

const API_BASE_URL = "";
const SESSION_KEY = "osaa.session";

type ErrorDetail = string | { code?: string; message?: string } | Array<{ msg?: string } | string>;

export class ApiError extends Error {
  status: number;
  detail: ErrorDetail | undefined;
  constructor(status: number, detail: ErrorDetail | undefined, message: string) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

export function clearSession(): void {
  removeSession();
}

function errorMessage(detail: ErrorDetail | undefined, fallback: string): string {
  if (typeof detail === "string") return detail;
  if (detail && !Array.isArray(detail)) return detail.message ?? fallback;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => (typeof item === "string" ? item : (item.msg ?? "Validation error")))
      .join("; ");
  }
  return fallback;
}

export async function apiRequest<T>(
  path: string,
  init: RequestInit = {},
  token?: string | null,
): Promise<T> {
  const headers = new Headers(init.headers);
  const accessToken = token === undefined ? getStoredToken() : token;
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  const response = await fetch(`${API_BASE_URL}${path}`, { ...init, headers });
  refreshToken(response);
  if (response.status === 204) return undefined as T;
  if (response.ok) return response.json() as Promise<T>;

  const body = (await response.json().catch(() => ({}))) as { detail?: ErrorDetail };
  if (response.status === 401 && getStoredToken()) {
    clearSession();
    window.dispatchEvent(new CustomEvent("auth:session-expired"));
  } else if (response.status === 403 && isPasswordChangeRequired(body.detail)) {
    window.dispatchEvent(new CustomEvent("auth:password-change-required"));
  }
  throw new ApiError(
    response.status,
    body.detail,
    errorMessage(body.detail, `Request failed (${response.status})`),
  );
}

export async function apiRequestText(path: string): Promise<string> {
  const token = getStoredToken();
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`${API_BASE_URL}${path}`, { headers });
  refreshToken(response);
  if (response.ok) return response.text();
  const body = (await response.json().catch(() => ({}))) as { detail?: ErrorDetail };
  if (response.status === 401 && getStoredToken()) {
    clearSession();
    window.dispatchEvent(new CustomEvent("auth:session-expired"));
  }
  throw new ApiError(
    response.status,
    body.detail,
    errorMessage(body.detail, `Request failed (${response.status})`),
  );
}

function refreshToken(response: Response): void {
  const token = response.headers.get("X-Refreshed-Token");
  if (token) updateSessionToken(token);
}

function isPasswordChangeRequired(detail: ErrorDetail | undefined): boolean {
  return Boolean(
    detail &&
    !Array.isArray(detail) &&
    typeof detail !== "string" &&
    detail.code === "password_change_required",
  );
}

function getStoredToken(): string | null {
  try {
    const session = JSON.parse(sessionStorage.getItem(SESSION_KEY) ?? "null") as {
      accessToken?: string;
    } | null;
    return session?.accessToken ?? null;
  } catch {
    clearSession();
    return null;
  }
}
