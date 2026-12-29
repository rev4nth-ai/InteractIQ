export interface AuthProfile {
  user_id: string | null;
  email?: string | null;
  display_name?: string | null;
  role?: string | null;
  auth_disabled?: boolean;
  /** The account waits for an administrator and can open nothing yet. */
  pending?: boolean;
  /** Open invitations to classrooms or schools. */
  invitations?: number;
}

export interface AuthSession {
  access_token: string | null;
  refresh_token: string | null;
  expires_at: number | null;
  profile: AuthProfile | null;
}

const KEY = "interactiq.auth";

export function readAuth(): AuthSession | null {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? (JSON.parse(raw) as AuthSession) : null;
  } catch {
    return null;
  }
}

export function writeAuth(session: AuthSession | null): void {
  if (!session) {
    localStorage.removeItem(KEY);
    return;
  }
  localStorage.setItem(KEY, JSON.stringify(session));
}

export function accessToken(): string | null {
  return readAuth()?.access_token ?? null;
}

export interface AuthCallbackTokens {
  access_token: string;
  refresh_token: string | null;
  expires_in: number;
  type: string | null;
}

/**
 * Tokens from a confirmation or password email. They are read from the part of the address
 * after "#", which browsers never send to a server.
 */
export function readAuthCallback(): AuthCallbackTokens | null {
  const params = new URLSearchParams(window.location.hash.replace(/^#/, ""));
  const access = params.get("access_token");
  if (!access) return null;
  return {
    access_token: access,
    refresh_token: params.get("refresh_token"),
    expires_in: Number(params.get("expires_in") || 3600),
    type: params.get("type"),
  };
}

export function clearAuthCallbackFromUrl(): void {
  window.history.replaceState({}, document.title, window.location.pathname + window.location.search);
}
