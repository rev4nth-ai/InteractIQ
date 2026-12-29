import { FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, recoverPassword } from "../api";

export function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const result = await recoverPassword(email);
      setNotice(result.message);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not request a password reset.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-md rounded-3xl border border-line bg-white p-8">
      <p className="text-sm font-medium text-accent">InteractIQ</p>
      <h1 className="mt-2 text-3xl font-semibold tracking-tight">Reset password</h1>
      <form className="mt-6 space-y-4" onSubmit={onSubmit}>
        <label className="block text-sm">
          Email
          <input className="mt-1 w-full rounded-xl border border-line px-3 py-2" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        </label>
        {error ? <p className="text-sm text-danger">{error}</p> : null}
        {notice ? <p className="text-sm text-muted">{notice}</p> : null}
        <button className="w-full rounded-full bg-accent px-4 py-2 text-sm font-semibold text-white" disabled={busy} type="submit">
          {busy ? "Sending…" : "Send reset email"}
        </button>
      </form>
      <p className="mt-4 text-sm text-muted">
        <Link to="/login" className="text-accent">Back to sign in</Link>
      </p>
    </div>
  );
}
