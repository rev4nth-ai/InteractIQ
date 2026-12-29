import { Link, Navigate } from "react-router-dom";
import { useAuth } from "../lib/AuthProvider";

export function AuthCallbackPage() {
  const { ready, profile } = useAuth();

  if (!ready) {
    return (
      <div className="mx-auto max-w-md rounded-3xl border border-line bg-white p-8">
        <p className="text-sm font-medium text-accent">InteractIQ</p>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight">Email confirmation</h1>
        <p className="mt-4 text-sm text-muted">Finishing sign-in from your email link…</p>
      </div>
    );
  }

  if (profile) {
    return <Navigate to="/" replace />;
  }

  return (
    <div className="mx-auto max-w-md rounded-3xl border border-line bg-white p-8">
      <p className="text-sm font-medium text-accent">InteractIQ</p>
      <h1 className="mt-2 text-3xl font-semibold tracking-tight">Email confirmation</h1>
      <p className="mt-4 text-sm text-muted">The email link did not include a session. Request a new confirmation or reset email.</p>
      <p className="mt-4 text-sm text-muted">
        <Link to="/login" className="text-accent">Go to sign in</Link>
      </p>
    </div>
  );
}
