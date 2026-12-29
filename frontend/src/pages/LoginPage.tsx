import { FormEvent, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ApiError } from "../api";
import { useAuth } from "../lib/AuthProvider";

export function LoginPage() {
  const { login, sessionExpired } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(email, password);
      const from = (location.state as { from?: string } | null)?.from || "/";
      navigate(from, { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not sign in.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-md rounded-3xl border border-line bg-white p-8">
      <p className="text-sm font-medium text-accent">InteractIQ</p>
      <h1 className="mt-2 text-3xl font-semibold tracking-tight">Sign in</h1>
      {sessionExpired ? <p className="mt-3 text-sm text-danger">Your session expired. Sign in again.</p> : null}
      <form className="mt-6 space-y-4" onSubmit={onSubmit}>
        <label className="block text-sm">
          Email
          <input className="mt-1 w-full rounded-xl border border-line px-3 py-2" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        </label>
        <label className="block text-sm">
          Password
          <input className="mt-1 w-full rounded-xl border border-line px-3 py-2" type="password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={8} />
        </label>
        {error ? <p className="text-sm text-danger">{error}</p> : null}
        <button className="w-full rounded-full bg-accent px-4 py-2 text-sm font-semibold text-white" disabled={busy} type="submit">
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
      <p className="mt-4 text-sm text-muted">
        <Link to="/forgot-password" className="text-accent">Forgot password?</Link>
        {" · "}
        <Link to="/register" className="text-accent">Create an account</Link>
      </p>
    </div>
  );
}
