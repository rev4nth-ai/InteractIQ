import { useEffect, useState } from "react";
import { ApiError, compareSessions, listSessions, type CompareSummary } from "../api";
import { formatClock, formatSeconds } from "../lib/format";
import type { Session } from "../types";

export function ComparePage() {
  const [sessions, setSessions] = useState<Session[]>([]);
  const [leftId, setLeftId] = useState("");
  const [rightId, setRightId] = useState("");
  const [left, setLeft] = useState<CompareSummary | null>(null);
  const [right, setRight] = useState<CompareSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listSessions()
      .then((rows) => setSessions(rows.filter((row) => row.status === "completed")))
      .catch((err: unknown) => setError(err instanceof ApiError ? err.message : "Could not load sessions."));
  }, []);

  const runCompare = async () => {
    setError(null);
    try {
      const payload = await compareSessions(leftId, rightId);
      setLeft(payload.left);
      setRight(payload.right);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not compare those sessions.");
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-semibold">Historical comparison</h1>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-muted">
          Compare two completed sessions using stored analytics. This is not a ranking of teaching quality.
        </p>
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        <SessionSelect label="First session" value={leftId} sessions={sessions} onChange={setLeftId} />
        <SessionSelect label="Second session" value={rightId} sessions={sessions} onChange={setRightId} />
      </div>
      <button
        type="button"
        disabled={!leftId || !rightId || leftId === rightId}
        onClick={() => void runCompare()}
        className="rounded-full bg-accent px-5 py-3 text-sm font-semibold text-white disabled:opacity-60"
      >
        Compare sessions
      </button>
      {error ? <p className="rounded-2xl bg-red-50 px-4 py-3 text-sm text-danger">{error}</p> : null}
      {left && right ? (
        <div className="grid gap-4 md:grid-cols-2">
          <SummaryCard summary={left} />
          <SummaryCard summary={right} />
        </div>
      ) : null}
    </div>
  );
}

function SessionSelect({
  label,
  value,
  sessions,
  onChange,
}: {
  label: string;
  value: string;
  sessions: Session[];
  onChange: (value: string) => void;
}) {
  return (
    <label className="block rounded-2xl border border-line bg-white p-4">
      <span className="mb-2 block text-sm font-medium">{label}</span>
      <select value={value} onChange={(event) => onChange(event.target.value)} className="w-full rounded-2xl border border-line px-4 py-3">
        <option value="">Select a completed session</option>
        {sessions.map((session) => (
          <option key={session.session_id} value={session.session_id}>
            {session.title}
          </option>
        ))}
      </select>
    </label>
  );
}

function SummaryCard({ summary }: { summary: CompareSummary }) {
  return (
    <section className="rounded-2xl border border-line bg-white p-5">
      <h2 className="text-lg font-semibold">{summary.title}</h2>
      <dl className="mt-4 space-y-2 text-sm">
        <div className="flex justify-between"><dt>Duration</dt><dd>{formatClock(summary.duration_s ?? 0)}</dd></div>
        <div className="flex justify-between"><dt>Teacher talk</dt><dd>{formatSeconds(summary.teacher_talk_s ?? 0)}</dd></div>
        <div className="flex justify-between"><dt>Student talk</dt><dd>{formatSeconds(summary.student_talk_s ?? 0)}</dd></div>
        <div className="flex justify-between"><dt>Speakers</dt><dd>{summary.speaker_count}</dd></div>
        <div className="flex justify-between"><dt>Questions</dt><dd>{summary.questions}</dd></div>
        <div className="flex justify-between"><dt>Lesson relevance</dt><dd>{summary.lesson_relevance_pct ?? "—"}</dd></div>
      </dl>
    </section>
  );
}
