import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { getConfig, getProfile, getProfileFor, login as apiLogin, logout as apiLogout, signup as apiSignup } from "../api";
import { WaitingPage } from "../pages/WaitingPage";
import { clearAuthCallbackFromUrl, readAuth, readAuthCallback, writeAuth, type AuthCallbackTokens, type AuthProfile } from "./auth";
import { classCapture } from "./classCapture";
import { clearActive, clearAllChunks } from "./recordingStore";

interface EmailLink {
  tokens: AuthCallbackTokens;
  email: string;
}

interface AuthContextValue {
  ready: boolean;
  authRequired: boolean;
  profile: AuthProfile | null;
  sessionExpired: boolean;
  /** A link from an email that wants to sign this browser in. Nothing happens until the person agrees. */
  emailLink: EmailLink | null;
  acceptEmailLink: () => Promise<string | null>;
  declineEmailLink: () => void;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, displayName?: string) => Promise<{ confirmationRequired: boolean }>;
  logout: () => Promise<void>;
  refreshProfile: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function store(tokens: { access_token: string; refresh_token?: string | null; expires_in?: number }, profile: AuthProfile | null): void {
  writeAuth({
    access_token: tokens.access_token,
    refresh_token: tokens.refresh_token ?? null,
    expires_at: Date.now() + Number(tokens.expires_in || 3600) * 1000,
    profile,
  });
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);
  const [authRequired, setAuthRequired] = useState(false);
  const [profile, setProfile] = useState<AuthProfile | null>(readAuth()?.profile ?? null);
  const [sessionExpired, setSessionExpired] = useState(false);
  const [emailLink, setEmailLink] = useState<EmailLink | null>(null);

  const refreshProfile = useCallback(async () => {
    setProfile(await getProfile());
  }, []);

  useEffect(() => {
    let cancelled = false;
    // Take the tokens out of the address at once, so they are not left in the history.
    const tokens = readAuthCallback();
    if (tokens) clearAuthCallbackFromUrl();
    (async () => {
      try {
        const config = await getConfig();
        if (cancelled) return;
        setAuthRequired(Boolean(config.auth_required));
        if (!config.auth_required) {
          setProfile({ user_id: null, display_name: "Local operator", role: "admin", auth_disabled: true });
          return;
        }
        if (tokens) {
          const owner = await getProfileFor(tokens.access_token).catch(() => null);
          if (!cancelled && owner?.email) setEmailLink({ tokens, email: owner.email });
        }
        if (!readAuth()?.access_token) {
          setProfile(null);
          return;
        }
        const me = await getProfile();
        if (cancelled) return;
        setProfile(me);
        setSessionExpired(false);
      } catch {
        if (!cancelled) {
          writeAuth(null);
          setProfile(null);
          setSessionExpired(true);
        }
      } finally {
        if (!cancelled) setReady(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      ready,
      authRequired,
      profile,
      sessionExpired,
      emailLink,
      acceptEmailLink: async () => {
        if (!emailLink) return null;
        store(emailLink.tokens, null);
        setEmailLink(null);
        setProfile(await getProfile());
        setSessionExpired(false);
        return emailLink.tokens.type;
      },
      declineEmailLink: () => setEmailLink(null),
      login: async (email, password) => {
        const body = await apiLogin(email, password);
        if (!body.access_token) throw new Error("Sign-in returned no session.");
        store({ access_token: body.access_token, refresh_token: body.refresh_token, expires_in: body.expires_in }, null);
        setProfile(await getProfile());
        setSessionExpired(false);
      },
      register: async (email, password, displayName) => {
        const body = await apiSignup(email, password, displayName);
        if (body.access_token) {
          store({ access_token: body.access_token, refresh_token: body.refresh_token, expires_in: body.expires_in }, null);
          setProfile(await getProfile());
          setSessionExpired(false);
          return { confirmationRequired: false };
        }
        return { confirmationRequired: Boolean(body.email_confirmation_required) };
      },
      logout: async () => {
        // Class audio must not stay behind on a shared computer.
        await classCapture.discard().catch(() => undefined);
        await clearAllChunks().catch(() => undefined);
        clearActive();
        try {
          await apiLogout();
        } finally {
          setProfile(null);
        }
      },
      refreshProfile,
    }),
    [ready, authRequired, profile, sessionExpired, emailLink, refreshProfile],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("AuthProvider is missing.");
  return value;
}

export function ProtectedRoute({ children }: { children: ReactNode }) {
  const { ready, authRequired, profile } = useAuth();
  const location = useLocation();
  if (!ready) {
    return <p className="p-6 text-muted">Checking your session…</p>;
  }
  if (authRequired && !profile) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  if (profile?.pending || (authRequired && profile?.role === "student")) {
    return <WaitingPage />;
  }
  return <>{children}</>;
}
