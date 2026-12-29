import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError, health, listClassrooms, listSessions, type Classroom } from "../api";
import { formatClock, formatWhen } from "../lib/format";
import { readActive } from "../lib/recordingStore";
import type { Session } from "../types";

export function DashboardPage() {
  const navigate = useNavigate();
  const [backend, setBackend] = useState<"checking" | "ok" | "down">("checking");
  const [sessions, setSessions] = useState<Session[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [classrooms, setClassrooms] = useState<Classroom[] | null>(null);
  const recovered = readActive();

  useEffect(() => {
    health()
      .then(() => setBackend("ok"))
      .catch(() => setBackend("down"));
    listClassrooms().then(setClassrooms).catch(() => setClassrooms(null));
    listSessions()
      .then(setSessions)
      .catch((err: unknown) => setError(err instanceof ApiError ? err.message : "Could not load recent classes."));
  }, []);

  const recent = sessions.slice(0, 5);
  const steps = [
    { done: Boolean(classrooms?.length), text: "Create a classroom", to: "/classrooms" },
    { done: sessions.length > 0, text: "Record or upload a class", to: "/start" },
    { done: sessions.some((row) => row.status === "completed"), text: "Read the report and check who the teacher is", to: "/sessions" },
    { done: Boolean(classrooms?.length) && sessions.some((row) => row.status === "completed" && row.classroom_id), text: "Add students, marks, and materials to the classroom", to: "/classrooms" },
  ];
  const starting = classrooms !== null && !error && steps.some((step) => !step.done);

  return (
    <div className="space-y-8">
      <section className="grid gap-8 lg:grid-cols-[1.3fr_0.7fr]">
        <div>
          <p className="text-sm font-medium text-accent">Classroom interaction analytics</p>
          <h1 className="mt-3 max-w-3xl text-4xl font-semibold leading-tight md:text-5xl">
            See who talks, what was asked, and what to teach next.
          </h1>
          <p className="mt-4 max-w-2xl text-base leading-7 text-muted">
            Record a lesson in the classroom or online, or upload a recording. The analysis runs on this server and no outside speech service hears the class.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link to="/start" className="rounded-full bg-accent px-5 py-3 text-sm font-semibold text-white">
              Start a new class
            </Link>
            <Link to="/sessions" className="rounded-full border border-line bg-white px-5 py-3 text-sm font-semibold">
              Session history
            </Link>
            <Link to="/classrooms" className="rounded-full border border-line bg-white px-5 py-3 text-sm font-semibold">
              Classrooms
            </Link>
            <Link to="/compare" className="rounded-full border border-line bg-white px-5 py-3 text-sm font-semibold">
              Compare sessions
            </Link>
            <Link to="/demo" className="rounded-full border border-line bg-white px-5 py-3 text-sm font-semibold">
              Previous test demo
            </Link>
          </div>
        </div>
        <aside className="rounded-[28px] border border-line bg-white p-6">
          <p className="text-sm font-medium">Backend health</p>
          <p className="mt-3 text-sm leading-6 text-muted">
            {backend === "checking" && "Checking the analytics service…"}
            {backend === "ok" && "The analytics service is ready."}
            {backend === "down" && "The analytics service is not reachable."}
          </p>
          <p className="mt-6 text-sm leading-6 text-muted">
            Classroom audio can include children. Recording starts only after you grant browser permissions.
            Delete a session from History to remove its recording and report.
          </p>
        </aside>
      </section>

      {starting ? (
        <section className="rounded-[28px] border border-line bg-white p-6">
          <h2 className="text-xl font-semibold">First steps</h2>
          <ol className="mt-4 space-y-2 text-sm">
            {steps.map((step, index) => (
              <li key={step.text} className="flex items-center gap-3">
                <span aria-hidden className={`grid h-6 w-6 place-items-center rounded-full text-xs font-semibold ${step.done ? "bg-emerald-50 text-emerald-800" : "bg-accent-soft text-accent"}`}>
                  {step.done ? "✓" : index + 1}
                </span>
                {step.done ? <span className="text-muted">{step.text} (done)</span> : <Link to={step.to} className="font-medium text-accent">{step.text}</Link>}
              </li>
            ))}
          </ol>
        </section>
      ) : null}

      {recovered ? (
        <div className="rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm">
          A previous class was interrupted.{" "}
          <button type="button" className="font-semibold underline" onClick={() => navigate(`/monitor/${recovered.sessionId}`)}>
            Recover {recovered.title}
          </button>
        </div>
      ) : null}

      <section className="rounded-[28px] border border-line bg-white p-6">
        <div className="flex items-center justify-between gap-4">
          <h2 className="text-2xl font-semibold">Recent class reports</h2>
          <Link to="/sessions" className="text-sm font-medium text-accent">
            View all
          </Link>
        </div>
        {error ? <p className="mt-4 text-sm text-danger">{error}</p> : null}
        <div className="mt-5 divide-y divide-line">
          {recent.length === 0 ? (
            <p className="py-4 text-sm text-muted">No class sessions yet.</p>
          ) : (
            recent.map((session) => (
              <button
                key={session.session_id}
                type="button"
                className="flex w-full items-center justify-between gap-4 py-4 text-left"
                onClick={() =>
                  navigate(
                    session.status === "completed"
                      ? `/report/${session.session_id}`
                      : session.status === "processing" || session.status === "uploaded"
                        ? `/processing/${session.session_id}`
                        : `/monitor/${session.session_id}`,
                  )
                }
              >
                <span>
                  <span className="block font-medium">{session.title}</span>
                  <span className="text-sm text-muted">{formatWhen(session.created_at)}</span>
                </span>
                <span className="text-sm text-muted">
                  {session.status} · {session.duration_s != null ? formatClock(session.duration_s) : "—"}
                </span>
              </button>
            ))
          )}
        </div>
      </section>
    </div>
  );
}
