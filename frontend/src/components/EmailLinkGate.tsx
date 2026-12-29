import { useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../lib/AuthProvider";
import { buttonClass, ErrorNote, quietButton } from "./ui";

/**
 * Ask before a link signs this browser in. Without this step, a link sent by someone else
 * could sign a teacher into the sender's account, and the next class would be saved there.
 */
export function EmailLinkGate({ children }: { children: ReactNode }) {
  const { emailLink, acceptEmailLink, declineEmailLink, profile } = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  if (!emailLink) return <>{children}</>;
  const recovery = emailLink.tokens.type === "recovery";
  return (
    <main className="mx-auto mt-16 max-w-md space-y-4 rounded-3xl border border-line bg-white p-8">
      <p className="text-sm font-medium text-accent">InteractIQ</p>
      <h1 className="text-2xl font-semibold">{recovery ? "Choose a new password" : "Finish signing in"}</h1>
      <p className="text-sm leading-6">
        This link is for <strong>{emailLink.email}</strong>. Continue only if this is your address and you asked for the email.
        {profile?.email && profile.email !== emailLink.email ? ` You are signed in as ${profile.email} now, and would be switched.` : ""}
      </p>
      <ErrorNote message={error} />
      <div className="flex flex-wrap gap-3">
        <button
          type="button"
          className={buttonClass}
          onClick={() => {
            acceptEmailLink()
              .then((type) => navigate(type === "recovery" ? "/reset-password" : "/", { replace: true }))
              .catch(() => setError("This link no longer works. Request a new one."));
          }}
        >
          Continue as {emailLink.email}
        </button>
        <button type="button" className={quietButton} onClick={declineEmailLink}>
          This is not me
        </button>
      </div>
    </main>
  );
}
