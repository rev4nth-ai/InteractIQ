import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Pause, Play, Square } from "lucide-react";
import { ApiError, getSession, startAnalyze, uploadRecording } from "../api";
import { StatusPill } from "../components/StatusPill";
import { classCapture, type CaptureResult, type CaptureSnapshot } from "../lib/classCapture";
import { formatClock } from "../lib/format";
import { clearActive, clearChunks, loadChunks, rememberActive } from "../lib/recordingStore";
import { extensionForMime } from "../lib/recordingMachine";
import { LIFECYCLE_LABELS } from "../lib/sessionLifecycle";

type Upload = Pick<CaptureResult, "blob" | "filename" | "micBlob">;

export function MonitorPage() {
  const { sessionId = "" } = useParams();
  const navigate = useNavigate();
  const [title, setTitle] = useState("Class session");
  const [inRoom, setInRoom] = useState(false);
  const [snap, setSnap] = useState<CaptureSnapshot>(classCapture.snapshot());
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [uploadRatio, setUploadRatio] = useState(0);
  const submittedRef = useRef(false);
  const [failed, setFailed] = useState<Upload | null>(null);
  const [interrupted, setInterrupted] = useState<Blob[] | null>(null);

  useEffect(() => classCapture.subscribe(setSnap), []);

  // A closed tab or a crash leaves the sound of this class in the browser. Offer it back.
  useEffect(() => {
    if (classCapture.snapshot().lifecycle !== "READY" && classCapture.snapshot().sessionId === sessionId) return;
    loadChunks(sessionId)
      .then((parts) => setInterrupted(parts.length ? parts : null))
      .catch(() => setInterrupted(null));
  }, [sessionId]);

  useEffect(() => {
    getSession(sessionId)
      .then((session) => {
        setTitle(session.title);
        setInRoom(session.source_platform === "classroom_microphone");
        if (session.status === "completed") navigate(`/report/${sessionId}`, { replace: true });
        else if (session.status === "processing" || session.status === "uploaded") {
          navigate(`/processing/${sessionId}`, { replace: true });
        }
      })
      .catch(() => setSubmitError("This class session could not be loaded."));
  }, [navigate, sessionId]);

  useEffect(() => {
    classCapture.setFinalizedHandler((result) => {
      void submit(result);
    });
    return () => classCapture.setFinalizedHandler(null);
  });

  const submit = async (result: Upload) => {
    if (submittedRef.current) return;
    submittedRef.current = true;
    setSubmitError(null);
    setFailed(null);
    classCapture.markUploading();
    rememberActive({ sessionId, title, phase: "finalizing" });
    try {
      await uploadRecording(sessionId, result.blob, result.filename, setUploadRatio, result.micBlob);
      classCapture.markAnalyzing();
      rememberActive({ sessionId, title, phase: "processing" });
      await startAnalyze(sessionId);
      await clearChunks(sessionId);
      classCapture.markReady();
      navigate(`/processing/${sessionId}`, { replace: true });
    } catch (err) {
      submittedRef.current = false;
      setFailed(result);
      setSubmitError(err instanceof ApiError ? err.message : "Could not upload the class recording.");
    }
  };

  const cancel = async () => {
    const recorded = snap.lifecycle === "RECORDING" || failed !== null || interrupted !== null;
    if (recorded && !window.confirm("Stop and delete this recording? It has not been uploaded and cannot be recovered.")) return;
    await classCapture.discard().catch(() => undefined);
    await clearChunks(sessionId).catch(() => undefined);
    clearActive();
    navigate("/");
  };

  const diagnostics = snap.diagnostics;
  const live = snap.lifecycle === "RECORDING" || snap.lifecycle === "ARMED";

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-accent">{LIFECYCLE_LABELS[snap.lifecycle]}</p>
          <h1 className="mt-1 text-4xl font-semibold">{title}</h1>
        </div>
        <StatusPill
          label={snap.paused ? "Paused" : snap.lifecycle === "RECORDING" ? "Recording" : LIFECYCLE_LABELS[snap.lifecycle]}
          tone={snap.lifecycle === "RECORDING" && !snap.paused ? "live" : "neutral"}
        />
      </div>

      <section className="rounded-[28px] border border-line bg-white p-6">
        <div className="grid gap-4 md:grid-cols-4">
          <Metric label="Recording timer" value={formatClock(diagnostics.durationMs / 1000)} />
          <Metric label="Teacher microphone" value={diagnostics.micDetected ? levelLabel(diagnostics.micLevel) : "Not in use"} />
          <Metric label="Class sound" value={diagnostics.meetAudioDetected ? levelLabel(diagnostics.meetLevel) : "Not detected"} />
          <Metric label="Mixed level" value={levelLabel(diagnostics.mixedLevel)} />
        </div>
        <p className="mt-5 text-sm leading-6 text-muted">
          Privacy: recording is visible only while this page is monitoring. InteractIQ is not using a hidden capture.
          Mixed audio is the analysis input. Separate microphone audio is kept only as a private teacher-reference
          for this session.
        </p>
      </section>

      {snap.notice ? <p className="rounded-2xl bg-accent-soft px-4 py-3 text-sm">{snap.notice}</p> : null}
      {diagnostics.warnings.map((warning) => (
        <p key={warning} className="rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm">
          {warning}
        </p>
      ))}
      {snap.error || submitError ? (
        <p className="rounded-2xl bg-red-50 px-4 py-3 text-sm text-danger" role="alert">
          {snap.error || submitError}
        </p>
      ) : null}

      {failed ? (
        <div className="space-y-3 rounded-2xl border border-line bg-white p-5 text-sm">
          <p>The recording is still in this browser. Keep this page open until the upload works.</p>
          <button type="button" className="rounded-full bg-accent px-5 py-3 text-sm font-semibold text-white" onClick={() => void submit(failed)}>
            Try the upload again
          </button>
        </div>
      ) : null}

      {interrupted && !failed && snap.lifecycle === "READY" ? (
        <div className="space-y-3 rounded-2xl border border-line bg-white p-5 text-sm">
          <p>
            This class was interrupted. About {formatClock(interrupted.length)} of sound is still in this browser. You can upload it, or start again.
          </p>
          <button
            type="button"
            className="rounded-full bg-accent px-5 py-3 text-sm font-semibold text-white"
            onClick={() => {
              const type = interrupted[0].type || "audio/webm";
              setInterrupted(null);
              void submit({ blob: new Blob(interrupted, { type }), filename: `class-recording.${extensionForMime(type)}`, micBlob: null });
            }}
          >
            Upload and analyse it
          </button>
        </div>
      ) : null}

      {snap.lifecycle === "READY" && !failed ? (
        <button
          type="button"
          className="rounded-full bg-accent px-5 py-3 text-sm font-semibold text-white"
          onClick={() => {
            setInterrupted(null);
            void (inRoom ? classCapture.startRoom(sessionId) : classCapture.startMonitoring(sessionId));
          }}
        >
          {interrupted ? "Start again and replace it" : "Start recording"}
        </button>
      ) : null}

      {live ? (
        <div className="flex flex-wrap gap-3">
          {snap.lifecycle === "RECORDING" && !snap.paused ? (
            <button type="button" onClick={() => classCapture.pause()} className="inline-flex items-center gap-2 rounded-full border border-line bg-white px-4 py-2.5 text-sm font-medium">
              <Pause size={16} aria-hidden /> Pause
            </button>
          ) : null}
          {snap.paused ? (
            <button type="button" onClick={() => classCapture.resume()} className="inline-flex items-center gap-2 rounded-full border border-line bg-white px-4 py-2.5 text-sm font-medium">
              <Play size={16} aria-hidden /> Resume
            </button>
          ) : null}
          <button
            type="button"
            onClick={() => classCapture.endClass()}
            className="inline-flex items-center gap-2 rounded-full bg-ink px-4 py-2.5 text-sm font-semibold text-white"
          >
            <Square size={16} aria-hidden /> End Class
          </button>
        </div>
      ) : null}

      {snap.lifecycle === "UPLOADING" || snap.lifecycle === "FINALIZING" || snap.lifecycle === "ANALYZING" ? (
        <p className="text-sm text-muted">
          {snap.lifecycle === "UPLOADING"
            ? `Uploading recording${uploadRatio ? ` · ${Math.round(uploadRatio * 100)}%` : "…"}`
            : "Finalizing the class and starting analysis…"}
        </p>
      ) : null}

      <button
        type="button"
        className="text-sm text-muted underline"
        onClick={() => void cancel()}
      >
        Cancel and return
      </button>
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-2xl bg-canvas px-4 py-3">
      <p className="text-xs uppercase tracking-wide text-muted">{label}</p>
      <p className="mt-1 text-lg font-semibold">{value}</p>
    </div>
  );
}

function levelLabel(value: number): string {
  if (value < 0.008) return "Quiet";
  if (value < 0.04) return "Low";
  if (value < 0.12) return "Active";
  return "Loud";
}
