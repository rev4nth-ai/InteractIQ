import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ApiError, getStatus, startAnalyze } from "../api";
import { StatusPill } from "../components/StatusPill";
import { formatClock, formatSeconds } from "../lib/format";
import { clearActive } from "../lib/recordingStore";
import { STAGE_LABELS, STAGE_ORDER, type Session } from "../types";

export function ProcessingPage() {
  const { sessionId = "" } = useParams();
  const navigate = useNavigate();
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    let timer = 0;

    const poll = async () => {
      try {
        const status = await getStatus(sessionId);
        if (cancelled) return;
        setSession(status);
        setError(null);
        if (status.status === "completed") {
          clearActive();
          navigate(`/report/${sessionId}`, { replace: true });
          return;
        }
        if (status.status === "uploaded" && !status.analysis_started) {
          await startAnalyze(sessionId);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.message : "Could not read processing status.");
        }
      }
      if (!cancelled) timer = window.setTimeout(poll, 1200);
    };

    void poll();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [navigate, sessionId]);

  const completed = useMemo(() => new Set(session?.completed_stages ?? []), [session]);
  const current = session?.stage ?? "preparing_audio";
  const failed = session?.status === "failed";

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <p className="text-sm font-medium text-accent">Analyzing</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-tight">{session?.title ?? "Class session"}</h1>
        <p className="mt-2 text-muted">
          Stages update only after the backend confirms them. Speech detection and transcription are confirmed together when the first pipeline artifacts are written.
        </p>
      </div>

      <section className="rounded-2xl border border-line bg-panel p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <StatusPill
            label={failed ? "Processing failed" : STAGE_LABELS[current] ?? "Processing"}
            tone={failed ? "bad" : "warn"}
          />
          <p className="text-sm text-muted">
            Session duration {session?.duration_s != null ? formatClock(session.duration_s) : "pending"}
            {" · "}
            Elapsed {formatSeconds(session?.elapsed_processing_s ?? 0, 0)}
          </p>
        </div>

        <ol className="mt-6 space-y-3">
          {STAGE_ORDER.map((stage) => {
            const done = completed.has(stage);
            const active = !done && current === stage && !failed;
            return (
              <li key={stage} className="flex items-center gap-3">
                <span
                  className={`grid h-7 w-7 place-items-center rounded-full text-xs font-semibold ${
                    done ? "bg-emerald-600 text-white" : active ? "bg-accent text-white" : "bg-slate-100 text-muted"
                  }`}
                >
                  {done ? "✓" : STAGE_ORDER.indexOf(stage) + 1}
                </span>
                <span className={done || active ? "font-medium" : "text-muted"}>{STAGE_LABELS[stage]}</span>
                <span className="ml-auto text-xs text-muted">
                  {done ? "Confirmed" : active ? "In progress" : "Waiting"}
                </span>
              </li>
            );
          })}
        </ol>
      </section>

      {error || session?.error ? (
        <div className="rounded-xl bg-red-50 px-4 py-3 text-sm text-danger" role="alert">
          <p>{error || session?.error}</p>
          {failed ? (
            <button
              type="button"
              className="mt-3 rounded-lg bg-white px-3 py-2 font-medium text-ink"
              onClick={() => {
                void startAnalyze(sessionId).catch((err: unknown) => {
                  setError(err instanceof ApiError ? err.message : "Retry failed.");
                });
              }}
            >
              Retry analysis
            </button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
