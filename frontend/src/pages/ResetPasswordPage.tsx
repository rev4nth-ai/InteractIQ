import { FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError, updatePassword } from "../api";

export function ResetPasswordPage() {
  const navigate = useNavigate();
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await updatePassword(password);
      navigate("/", { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update the password.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-md rounded-3xl border border-line bg-white p-8">
      <p className="text-sm font-medium text-accent">InteractIQ</p>
      <h1 className="mt-2 text-3xl font-semibold tracking-tight">Choose a new password</h1>
      <form className="mt-6 space-y-4" onSubmit={onSubmit}>
        <label className="block text-sm">
          New password
          <input className="mt-1 w-full rounded-xl border border-line px-3 py-2" type="password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={8} />
        </label>
        {error ? <p className="text-sm text-danger">{error}</p> : null}
        <button className="w-full rounded-full bg-accent px-4 py-2 text-sm font-semibold text-white" disabled={busy} type="submit">
          {busy ? "Saving…" : "Save password"}
        </button>
      </form>
      <p className="mt-4 text-sm text-muted">
        <Link to="/login" className="text-accent">Back to sign in</Link>
      </p>
    </div>
  );
}
