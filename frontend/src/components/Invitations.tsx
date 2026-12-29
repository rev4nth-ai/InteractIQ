import { useCallback, useEffect, useState } from "react";
import { useAuth } from "../lib/AuthProvider";
import * as learning from "../learningApi";
import { buttonClass, ErrorNote, quietButton } from "./ui";

const ROLES: Record<string, string> = {
  teacher: "view and change it",
  reviewer: "view it",
  school_admin: "manage it",
  coordinator: "see its totals",
};

/** Open invitations of the signed-in person. Nobody is added to a classroom without agreeing here. */
export function Invitations() {
  const { refreshProfile } = useAuth();
  const [rows, setRows] = useState<learning.Invitation[]>([]);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    learning.myInvitations().then(setRows).catch(() => setRows([]));
  }, []);
  useEffect(load, [load]);

  const answer = (id: string, accept: boolean) => {
    setError(null);
    learning
      .answerInvitation(id, accept)
      .then(refreshProfile)
      .then(load)
      .catch((err: unknown) => setError(learning.errorText(err, "That did not work. Try again.")));
  };

  if (rows.length === 0 && !error) return null;
  return (
    <section aria-label="Invitations" className="mb-6 space-y-3">
      <ErrorNote message={error} />
      {rows.map((row) => (
        <div key={row.invitation_id} className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-line bg-white p-4 text-sm leading-6">
          <p>
            {row.invited_by_name || row.invited_by_email || "Someone"}
            {row.invited_by_email && row.invited_by_name !== row.invited_by_email ? ` (${row.invited_by_email})` : ""} invites you to the{" "}
            {row.scope_type} <strong>{row.place}</strong>. You could {ROLES[row.role] ?? "open it"}.
          </p>
          <span className="flex gap-2">
            <button type="button" className={buttonClass} onClick={() => answer(row.invitation_id, true)}>
              Accept
            </button>
            <button type="button" className={quietButton} onClick={() => answer(row.invitation_id, false)}>
              Decline
            </button>
          </span>
        </div>
      ))}
    </section>
  );
}
