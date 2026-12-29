import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import * as admin from "../adminApi";
import { buttonClass, count, Empty, ErrorNote, Panel, quietButton, Table } from "../components/ui";
import { useAuth } from "../lib/AuthProvider";
import { formatWhen } from "../lib/format";
import { errorText } from "../learningApi";

const ROLE_NAMES: Record<string, string> = { admin: "Administrator", teacher: "Teacher", reviewer: "Reviewer, reads only", student: "No access" };
const ACTIONS: Record<string, string> = {
  listen: "listened to a recording",
  delete_session: "deleted a class",
  delete_classroom: "deleted a classroom",
  delete_student: "removed a student",
  delete_material: "deleted a document",
  delete_assessment: "deleted a test",
  change_marks: "changed marks",
  replace_marks: "uploaded marks again",
  merge_students: "joined two student entries",
  correct_speakers: "corrected voices",
  annotation_draft: "saved an annotation draft",
  annotation_verified: "verified an annotation",
  reanalyse: "analysed a class again",
  accept_invitation: "accepted an invitation",
  remove_member: "removed someone's access",
};
const describe = (action: string) => ACTIONS[action] ?? action.replaceAll("_", " ");

export function AdminPage() {
  const { profile } = useAuth();
  const [accounts, setAccounts] = useState<admin.Account[] | null>(null);
  const [status, setStatus] = useState<admin.SiteStatus | null>(null);
  const [usage, setUsage] = useState<admin.Usage | null>(null);
  const [activity, setActivity] = useState<admin.Activity[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    const failed = (err: unknown) => setError(errorText(err, "Could not load the administrator view."));
    admin.getAccounts().then(setAccounts).catch(failed);
    admin.getStatus().then(setStatus).catch(failed);
    admin.getUsage().then(setUsage).catch(failed);
    admin.getActivity().then(setActivity).catch(failed);
  }, []);
  useEffect(load, [load]);

  const change = (account: admin.Account, role: string) => {
    setError(null);
    admin
      .setRole(account.user_id, role)
      .then(load)
      .catch((err: unknown) => setError(errorText(err, "Could not change the role.")));
  };

  if (profile && profile.role !== "admin") return <Empty>Only an administrator can open this page.</Empty>;
  const waiting = accounts?.filter((account) => account.pending) ?? [];
  const problems = status
    ? [
        status.database.ready ? null : `The database does not answer: ${status.database.error ?? "no details"}.`,
        status.disk.free_gb < 5 ? `Only ${status.disk.free_gb} GB of disk space is left. New recordings are refused below about 3 GB.` : null,
        status.ai.ready ? null : `The AI assistant is off: ${status.ai.reason ?? "no details"}.`,
      ].filter(Boolean)
    : [];

  return (
    <div className="space-y-6">
      <h1 className="text-3xl font-semibold">Administration</h1>
      <ErrorNote message={error} />
      <Panel title="Accounts waiting for approval">
        {!accounts ? <Empty>Loading accounts…</Empty> : null}
        {accounts && waiting.length === 0 ? <Empty>Nobody is waiting.</Empty> : null}
        <ul className="divide-y divide-line text-sm">
          {waiting.map((account) => (
            <li key={account.user_id} className="flex flex-wrap items-center justify-between gap-3 py-3">
              <span>
                <span className="font-medium">{account.display_name || account.email}</span>
                {account.display_name && account.display_name !== account.email ? <span className="text-muted"> {account.email}</span> : null}
              </span>
              <span className="flex flex-wrap gap-2">
                <button type="button" className={buttonClass} onClick={() => change(account, "teacher")}>
                  Approve as teacher
                </button>
                <button type="button" className={quietButton} onClick={() => change(account, "reviewer")}>
                  Approve as reviewer
                </button>
                <button type="button" className={quietButton} onClick={() => change(account, "student")}>
                  Refuse
                </button>
              </span>
            </li>
          ))}
        </ul>
        <p className="mt-3 text-xs leading-5 text-muted">Approve only people you know. A teacher can record classes, and recordings can include children.</p>
      </Panel>

      <Panel title="Site">
        {!status ? <Empty>Checking…</Empty> : null}
        {status ? (
          <div className="space-y-4 text-sm leading-6">
            {problems.length ? (
              <ul className="list-disc rounded-2xl bg-amber-50 py-3 pl-9 pr-4 text-amber-950">{problems.map((text) => <li key={text}>{text}</li>)}</ul>
            ) : (
              <p>Everything needed is running.</p>
            )}
            <p className="text-muted">
              {count(status.sessions.completed ?? 0, "report")}, {status.sessions.processing ?? 0} in analysis, {status.sessions.failed ?? 0} failed. Free disk space {status.disk.free_gb} of{" "}
              {status.disk.total_gb} GB.
              {status.memory ? ` Free memory ${status.memory.available_gb} of ${status.memory.total_gb} GB.` : ""} Video analysis is {status.video_analysis ? "on" : "off"}.
            </p>
            {status.failed_sessions.length ? (
              <Table head={["Failed class", "Reason", "When"]}>
                {status.failed_sessions.map((row) => (
                  <tr key={row.session_id} className="border-t border-line">
                    <td className="py-2 pr-4">
                      <Link to={`/processing/${row.session_id}`} className="font-medium text-accent">
                        {row.title}
                      </Link>
                    </td>
                    <td className="pr-4">{row.error}</td>
                    <td>{formatWhen(row.updated_at)}</td>
                  </tr>
                ))}
              </Table>
            ) : null}
          </div>
        ) : null}
      </Panel>

      <Panel title="Use by month">
        {usage?.usage.length === 0 ? <Empty>No analysed classes yet.</Empty> : null}
        {usage?.usage.length ? (
          <Table head={["Month", "School", "Recordings", "Class hours", "Computing hours"]}>
            {usage.usage.map((row) => (
              <tr key={`${row.month}-${row.school}`} className="border-t border-line">
                <td className="py-2 pr-4">{row.month}</td>
                <td className="pr-4">{row.school}</td>
                <td className="pr-4">{row.recordings}</td>
                <td className="pr-4">{row.hours}</td>
                <td>{row.processing_hours}</td>
              </tr>
            ))}
          </Table>
        ) : null}
        {usage ? <p className="mt-3 text-xs text-muted">{usage.note}</p> : null}
      </Panel>

      <Panel title="All accounts">
        {accounts ? (
          <Table head={["Name", "Email", "Access"]}>
            {accounts
              .filter((account) => !account.pending)
              .map((account) => (
                <tr key={account.user_id} className="border-t border-line">
                  <td className="py-2 pr-4 font-medium">{account.display_name || "—"}</td>
                  <td className="pr-4">{account.email}</td>
                  <td>
                    <select
                      aria-label={`Access of ${account.email}`}
                      value={account.role}
                      onChange={(event) => {
                        const role = event.target.value;
                        if (window.confirm(`Change ${account.email} to "${ROLE_NAMES[role]}"?`)) change(account, role);
                      }}
                      className="rounded-xl border border-line bg-white px-3 py-1.5"
                    >
                      {Object.entries(ROLE_NAMES).map(([role, name]) => (
                        <option key={role} value={role}>
                          {name}
                        </option>
                      ))}
                    </select>
                  </td>
                </tr>
              ))}
          </Table>
        ) : null}
      </Panel>

      <Panel title="Recent activity">
        {activity?.length === 0 ? <Empty>Nothing yet.</Empty> : null}
        {activity?.length ? (
          <ul className="max-h-96 space-y-1 overflow-auto text-sm">
            {activity.map((row) => (
              <li key={row.id}>
                <span className="text-muted">{formatWhen(row.at)}</span> {row.email ?? "Local operator"} {describe(row.action)}
              </li>
            ))}
          </ul>
        ) : null}
        <p className="mt-3 text-xs text-muted">The log holds who did what and when. It never holds names of students, marks, or words from a class.</p>
      </Panel>
    </div>
  );
}
