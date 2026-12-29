import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, getReport, listSessions } from "../api";
import { FEATURED_SESSION_IDS, V1_CHARTS, V1_RECORDINGS } from "../data/v1Evaluation";
import { formatClock, formatPct, formatSeconds } from "../lib/format";
import type { ReportPayload, Session } from "../types";

function metric(value: number, digits = 3): string {
  return value.toFixed(digits);
}

export function DemoPage() {
  const [sessions, setSessions] = useState<Session[]>([]);
  const [reports, setReports] = useState<Record<string, ReportPayload>>({});
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    listSessions()
      .then(async (rows) => {
        if (cancelled) return;
        setSessions(rows);
        const completed = rows.filter((row) => row.status === "completed");
        const loaded = await Promise.all(
          completed.map(async (row) => {
            try {
              return [row.session_id, await getReport(row.session_id)] as const;
            } catch {
              return null;
            }
          }),
        );
        if (cancelled) return;
        const next: Record<string, ReportPayload> = {};
        for (const item of loaded) {
          if (item) next[item[0]] = item[1];
        }
        setReports(next);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof ApiError ? err.message : "Could not load previously tested sessions.");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const completed = useMemo(() => sessions.filter((session) => session.status === "completed"), [sessions]);
  const featured = FEATURED_SESSION_IDS.map((id) => completed.find((session) => session.session_id === id)).filter(
    (session): session is Session => Boolean(session),
  );

  return (
    <div className="space-y-8">
      <section>
        <p className="text-sm font-medium text-accent">Previously tested results</p>
        <h1 className="mt-2 text-4xl font-semibold tracking-tight">Demo and validation</h1>
        <p className="mt-3 max-w-3xl text-base leading-7 text-muted">
          This page shows the labelled v1 classroom evaluation and the class reports that were already processed
          on this deployment. Speaker IDs stay anonymous. Lesson scores are lexical indicators, not learning grades.
        </p>
      </section>

      <section className="rounded-[28px] border border-line bg-white p-6">
        <h2 className="text-2xl font-semibold">V1 labelled evaluation</h2>
        <p className="mt-2 max-w-3xl text-sm leading-6 text-muted">
          Recordings A, B, and C were scored on a 600 second labelled window. DER-like is a frame-level collar
          metric, not NIST DER. The labels follow published caption timing, which counts pauses as speech, so they
          are a rough reference and not human-verified ground truth. The original v1 transcript files are not stored in this deployment, so the
          scorecards and charts below are the available v1 results.
        </p>
        <div className="mt-6 grid gap-4 lg:grid-cols-3">
          {V1_RECORDINGS.map((recording) => (
            <article key={recording.id} className="rounded-2xl border border-line p-5">
              <p className="text-sm font-medium text-accent">{recording.label}</p>
              <p className="mt-1 text-xs text-muted">{recording.id}</p>
              <dl className="mt-4 space-y-2 text-sm">
                <div className="flex justify-between gap-3">
                  <dt className="text-muted">DER-like</dt>
                  <dd className="font-medium">{metric(recording.eval.der)}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-muted">Speakers pred / labelled</dt>
                  <dd className="font-medium">
                    {recording.eval.speaker_count_pred} / {recording.eval.speaker_count_gt}
                  </dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-muted">Teacher talk error</dt>
                  <dd className="font-medium">{formatSeconds(recording.eval.teacher_talk_abs_error_s)}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-muted">Student talk</dt>
                  <dd className="font-medium">{formatSeconds(recording.studentTalkS)}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-muted">Teacher question F1</dt>
                  <dd className="font-medium">{metric(recording.eval.questions_teacher.f1)}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-muted">Student question F1</dt>
                  <dd className="font-medium">{metric(recording.eval.questions_student.f1)}</dd>
                </div>
              </dl>
              <p className="mt-4 text-sm leading-6 text-muted">{recording.note}</p>
            </article>
          ))}
        </div>
        <div className="mt-6 grid gap-4 md:grid-cols-2">
          {V1_CHARTS.map((chart) => (
            <figure key={chart.src} className="overflow-hidden rounded-2xl border border-line bg-canvas p-3">
              <img src={chart.src} alt={chart.alt} className="h-auto w-full" />
            </figure>
          ))}
        </div>
      </section>

      <section className="rounded-[28px] border border-line bg-white p-6">
        <h2 className="text-2xl font-semibold">Live reports from earlier tests</h2>
        <p className="mt-2 text-sm leading-6 text-muted">
          These completed sessions are the recordings already analysed on the live host. Open a report to review
          talk time, speakers, questions, and the transcript.
        </p>
        {error ? <p className="mt-4 text-sm text-danger">{error}</p> : null}
        {featured.length > 0 ? (
          <div className="mt-6 grid gap-4 lg:grid-cols-3">
            {featured.map((session) => {
              const report = reports[session.session_id];
              const metrics = report?.result.metrics;
              return (
                <article key={session.session_id} className="rounded-2xl border border-line p-5">
                  <p className="text-sm font-medium text-accent">Featured test</p>
                  <h3 className="mt-2 text-lg font-semibold">{session.title}</h3>
                  <p className="mt-1 text-sm text-muted">
                    {session.duration_s != null ? formatClock(session.duration_s) : "—"}
                    {session.processing_duration_s != null ? ` · processed in ${formatSeconds(session.processing_duration_s)}` : ""}
                  </p>
                  {metrics ? (
                    <dl className="mt-4 space-y-2 text-sm">
                      <div className="flex justify-between gap-3">
                        <dt className="text-muted">Teacher talk</dt>
                        <dd>{formatPct(metrics.teacher_talk_pct)}</dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt className="text-muted">Student talk</dt>
                        <dd>{formatPct(metrics.student_talk_pct)}</dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt className="text-muted">Questions</dt>
                        <dd>{metrics.questions_teacher + metrics.questions_student}</dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt className="text-muted">Speakers</dt>
                        <dd>{report?.result.speakers.length ?? "—"}</dd>
                      </div>
                    </dl>
                  ) : (
                    <p className="mt-4 text-sm text-muted">Loading the saved report…</p>
                  )}
                  <Link to={`/report/${session.session_id}`} className="mt-4 inline-flex text-sm font-semibold text-accent">
                    Open report
                  </Link>
                </article>
              );
            })}
          </div>
        ) : null}
        <div className="mt-6 divide-y divide-line">
          {completed.length === 0 && !error ? <p className="py-4 text-sm text-muted">No completed test reports are available for this account.</p> : null}
          {completed.map((session) => {
            const report = reports[session.session_id];
            return (
              <div key={session.session_id} className="flex flex-wrap items-center justify-between gap-3 py-4">
                <div>
                  <p className="font-medium">{session.title}</p>
                  <p className="text-sm text-muted">
                    {session.duration_s != null ? formatClock(session.duration_s) : "—"}
                    {report
                      ? ` · ${report.result.speakers.length} ${report.result.speakers.length === 1 ? "speaker" : "speakers"} · ${report.result.questions.length} ${report.result.questions.length === 1 ? "question" : "questions"}`
                      : ""}
                  </p>
                </div>
                <Link to={`/report/${session.session_id}`} className="text-sm font-semibold text-accent">
                  Open report
                </Link>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
