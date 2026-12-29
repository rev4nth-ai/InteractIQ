import { useAuth } from "../lib/AuthProvider";

export function ProfilePage() {
  const { profile, logout } = useAuth();
  return (
    <div className="max-w-xl space-y-4">
      <p className="text-sm font-medium text-accent">Account</p>
      <h1 className="text-3xl font-semibold tracking-tight">Your profile</h1>
      <dl className="rounded-3xl border border-line bg-white p-6 text-sm">
        <div className="flex justify-between gap-4 py-2">
          <dt className="text-muted">Name</dt>
          <dd>{profile?.display_name || "—"}</dd>
        </div>
        <div className="flex justify-between gap-4 py-2">
          <dt className="text-muted">Email</dt>
          <dd>{profile?.email || "—"}</dd>
        </div>
        <div className="flex justify-between gap-4 py-2">
          <dt className="text-muted">Role</dt>
          <dd>{profile?.role || "—"}</dd>
        </div>
      </dl>
      <button type="button" className="rounded-full border border-line px-4 py-2 text-sm font-medium" onClick={() => void logout()}>
        Sign out
      </button>
    </div>
  );
}
