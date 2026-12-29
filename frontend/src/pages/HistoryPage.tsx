import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError, deleteSession, listSessions } from "../api";
import { formatClock, formatWhen } from "../lib/format";
import type { Session } from "../types";

export function HistoryPage() {
  const navigate = useNavigate();
  const [sessions, setSessions] = useState<Session[]>([]);
  const [error, setError] = useState<string | null>(null);

  const refresh = () => {
    listSessions()
      .then(setSessions)
      .catch((err: unknown) => setError(err instanceof ApiError ? err.message : "Could not load sessions."));
  };

  useEffect(() => {
    refresh();
  }, []);

  const openSession = (session: Session) => {
    if (session.status === "completed") navigate(`/report/${session.session_id}`);
    else if (session.status === "processing" || session.status === "uploaded") {
      navigate(`/processing/${session.session_id}`);
    } else if (session.source_type === "local_file" || session.source_type === "google_drive") {
      navigate("/start");
    } else navigate(`/monitor/${session.session_id}`);
  };

  return (
    <div className="space-y-6">
      <div className="flex items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight">Session history</h1>
          <p className="mt-2 text-muted">Recordings are kept in private InteractIQ storage until you delete the session.</p>
        </div>
        <Link to="/start" className="rounded-full bg-accent px-4 py-2.5 text-sm font-semibold text-white">
          Start a new class
        </Link>
      </div>
      {error ? <p className="rounded-xl bg-red-50 px-4 py-3 text-sm text-danger">{error}</p> : null}
      <div className="overflow-hidden rounded-2xl border border-line bg-panel">
        <table className="w-full text-left text-sm">
          <thead className="bg-canvas text-muted">
            <tr>
              <th className="px-4 py-3 font-medium">Title</th>
              <th className="px-4 py-3 font-medium">Status</th>
              <th className="px-4 py-3 font-medium">Duration</th>
              <th className="px-4 py-3 font-medium">Created</th>
              <th className="px-4 py-3 font-medium"> </th>
            </tr>
          </thead>
          <tbody>
            {sessions.length === 0 ? (
              <tr>
                <td className="px-4 py-6 text-muted" colSpan={5}>
                  No class sessions yet.
                </td>
              </tr>
            ) : (
              sessions.map((session) => (
                <tr key={session.session_id} className="border-t border-line">
                  <td className="px-4 py-3 font-medium">{session.title}</td>
                  <td className="px-4 py-3 capitalize">{session.status}</td>
                  <td className="px-4 py-3">{session.duration_s != null ? formatClock(session.duration_s) : "—"}</td>
                  <td className="px-4 py-3">{formatWhen(session.created_at)}</td>
                  <td className="px-4 py-3 text-right">
                    <button type="button" className="mr-3 font-medium text-accent" onClick={() => openSession(session)}>
                      Open
                    </button>
                    <button
                      type="button"
                      className="font-medium text-danger"
                      onClick={() => {
                        if (!window.confirm("Delete this session, its recording, and its report?")) return;
                        void deleteSession(session.session_id)
                          .then(refresh)
                          .catch((err: unknown) =>
                            setError(err instanceof ApiError ? err.message : "Delete failed."),
                          );
                      }}
                    >
                      Delete
                    </button>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
