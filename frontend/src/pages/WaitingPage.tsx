import { useState } from "react";
import { Invitations } from "../components/Invitations";
import { buttonClass, quietButton } from "../components/ui";
import { useAuth } from "../lib/AuthProvider";

export function WaitingPage() {
  const { profile, logout, refreshProfile } = useAuth();
  const [checked, setChecked] = useState(false);
  return (
    <main className="mx-auto mt-16 max-w-xl space-y-6 px-4">
      <div className="rounded-3xl border border-line bg-white p-8">
        <p className="text-sm font-medium text-accent">InteractIQ</p>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight">
          {profile?.pending ? "Your account is waiting for approval" : "This account cannot open classrooms"}
        </h1>
        <p className="mt-4 text-sm leading-6 text-muted">
          You are signed in as {profile?.email}. Classroom recordings can include children, so an administrator must approve each new account.
          If a colleague invited you, accept the invitation below to start at once.
        </p>
        <div className="mt-6 flex flex-wrap gap-3">
          <button type="button" className={buttonClass} onClick={() => void refreshProfile().then(() => setChecked(true))}>
            Check again
          </button>
          <button type="button" className={quietButton} onClick={() => void logout()}>
            Sign out
          </button>
        </div>
        {checked ? <p role="status" className="mt-4 text-sm text-muted">Not approved yet. Ask your school's InteractIQ administrator.</p> : null}
      </div>
      <Invitations />
    </main>
  );
}
