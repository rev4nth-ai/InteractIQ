import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { Pause, Play, Square } from "lucide-react";
import { ApiError, getSession, startAnalyze, uploadRecording } from "../api";
import { StatusPill } from "../components/StatusPill";
import { Waveform } from "../components/Waveform";
import { useClassRecorder, type RecorderResult } from "../hooks/useClassRecorder";
import { formatClock } from "../lib/format";
import { recordingIsSubmittable } from "../lib/recordingMachine";
import { clearActive, clearChunks, loadChunks, rememberActive } from "../lib/recordingStore";

const autostartedSessions = new Set<string>();

export function RecordPage() {
  const { sessionId = "" } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const autostart = Boolean((location.state as { autostart?: boolean } | null)?.autostart);
  const [title, setTitle] = useState((location.state as { title?: string } | null)?.title ?? "Class session");
  const [lifecycle, setLifecycle] = useState("Ready");
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [uploadRatio, setUploadRatio] = useState(0);
  const submittedRef = useRef(false);

  const submitRecording = useCallback(
    async (result: RecorderResult) => {
      if (submittedRef.current) return;
      submittedRef.current = true;
      setLifecycle("Finalizing");
      rememberActive({ sessionId, title, phase: "finalizing" });
      try {
        setLifecycle("Uploading");
        await uploadRecording(sessionId, result.blob, result.filename, setUploadRatio);
        setLifecycle("Analyzing");
        rememberActive({ sessionId, title, phase: "processing" });
        await startAnalyze(sessionId);
        await clearChunks(sessionId);
        navigate(`/processing/${sessionId}`, { replace: true });
      } catch (err) {
        submittedRef.current = false;
        setSubmitError(err instanceof ApiError ? err.message : "Could not submit the recording.");
        setLifecycle("Ready");
      }
    },
    [navigate, sessionId, title],
  );

  const recorder = useClassRecorder({
    sessionId,
    title,
    onFinalized: (result) => {
      void submitRecording(result);
    },
  });

  useEffect(() => {
    getSession(sessionId)
      .then((session) => {
        setTitle(session.title);
        if (session.status === "completed") navigate(`/report/${sessionId}`, { replace: true });
        else if (session.status === "processing" || session.status === "uploaded") {
          navigate(`/processing/${sessionId}`, { replace: true });
        }
      })
      .catch(() => setSubmitError("This class session could not be loaded."));
  }, [navigate, sessionId]);

  useEffect(() => {
    if (!autostart || autostartedSessions.has(sessionId)) return;
    autostartedSessions.add(sessionId);
    void recorder.startDisplayCapture();
  }, [autostart, recorder, sessionId]);

  useEffect(() => {
    if (autostart) return;
    void loadChunks(sessionId).then(async (chunks) => {
      if (!chunks.length || submittedRef.current) return;
      const blob = new Blob(chunks, { type: chunks[0]?.type || "audio/webm" });
      if (!recordingIsSubmittable(blob.size, 1000)) return;
      setLifecycle("Finalizing");
      await submitRecording({
        blob,
        mimeType: blob.type,
        filename: "class-recording.webm",
        durationMs: 1000,
        source: "display",
        reason: "recovered",
      });
    });
  }, [autostart, sessionId, submitRecording]);

  useEffect(() => {
    if (recorder.phase === "recording") setLifecycle("Recording");
    if (recorder.phase === "paused") setLifecycle("Paused");
    if (recorder.phase === "finalizing") setLifecycle("Finalizing");
  }, [recorder.phase]);

  const retryStart = () => {
    autostartedSessions.add(sessionId);
    void recorder.startDisplayCapture();
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-accent">{lifecycle}</p>
          <h1 className="mt-1 text-3xl font-semibold tracking-tight">{title}</h1>
        </div>
        <StatusPill
          label={recorder.phase === "paused" ? "Paused" : recorder.phase === "recording" ? "Recording" : lifecycle}
          tone={recorder.phase === "recording" ? "live" : "neutral"}
        />
      </div>

      <section className="rounded-2xl border border-line bg-panel p-6 shadow-sm">
        <div className="grid gap-4 md:grid-cols-3">
          <Metric label="Elapsed time" value={formatClock(recorder.elapsedMs / 1000)} />
          <Metric label="Audio capture" value={recorder.audioOk ? "Audio track live" : "Waiting for audio"} />
          <Metric
            label="Screen sharing"
            value={recorder.shareOk ? "Sharing active" : recorder.source === "microphone" ? "Microphone fallback" : "Not sharing"}
          />
        </div>
        <div className="mt-6">
          <Waveform analyser={recorder.analyser} active={recorder.phase === "recording"} />
        </div>
        <p className="mt-3 text-sm text-muted">
          {recorder.source === "microphone"
            ? "Audio source: microphone fallback."
            : "Audio source: shared screen, window, or tab when the browser provides it."}
        </p>
      </section>

      {recorder.notice ? (
        <p className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-950">{recorder.notice}</p>
      ) : null}
      {recorder.error || submitError ? (
        <p className="rounded-xl bg-red-50 px-4 py-3 text-sm text-danger" role="alert">
          {recorder.error || submitError}
        </p>
      ) : null}

      {recorder.phase === "needs_microphone" ? (
        <div className="flex flex-wrap gap-3">
          <button
            type="button"
            onClick={() => void recorder.startMicrophoneFallback()}
            className="rounded-xl bg-accent px-4 py-2.5 font-semibold text-white"
          >
            Record with microphone
          </button>
          <button type="button" onClick={retryStart} className="rounded-xl border border-line bg-white px-4 py-2.5 font-medium">
            Try screen sharing again
          </button>
        </div>
      ) : null}

      {recorder.phase === "idle" || recorder.phase === "error" ? (
        <div className="flex flex-wrap gap-3">
          <button
            type="button"
            onClick={retryStart}
            className="rounded-xl bg-accent px-4 py-2.5 font-semibold text-white"
          >
            Share Screen & Start Recording
          </button>
          <button
            type="button"
            onClick={() => void recorder.startMicrophoneFallback()}
            className="rounded-xl border border-line bg-white px-4 py-2.5 font-medium"
          >
            Record with microphone
          </button>
        </div>
      ) : null}

      {recorder.phase === "recording" || recorder.phase === "paused" ? (
        <div className="flex flex-wrap gap-3">
          {recorder.phase === "recording" ? (
            <button type="button" onClick={recorder.pause} className="inline-flex items-center gap-2 rounded-xl border border-line bg-white px-4 py-2.5 font-medium">
              <Pause size={16} aria-hidden /> Pause Recording
            </button>
          ) : (
            <button type="button" onClick={recorder.resume} className="inline-flex items-center gap-2 rounded-xl border border-line bg-white px-4 py-2.5 font-medium">
              <Play size={16} aria-hidden /> Resume Recording
            </button>
          )}
          <button
            type="button"
            onClick={recorder.stop}
            className="inline-flex items-center gap-2 rounded-xl bg-ink px-4 py-2.5 font-semibold text-white"
          >
            <Square size={16} aria-hidden /> Stop Recording
          </button>
        </div>
      ) : null}

      {lifecycle === "Uploading" || lifecycle === "Analyzing" || recorder.phase === "finalizing" ? (
        <p className="text-sm text-muted">
          {lifecycle === "Uploading"
            ? `Uploading recording${uploadRatio ? ` · ${Math.round(uploadRatio * 100)}%` : "…"}`
            : "Finalizing the recording and starting analysis…"}
        </p>
      ) : null}

      <button
        type="button"
        className="text-sm text-muted underline"
        onClick={() => {
          clearActive();
          void recorder.discardLocal();
          navigate("/");
        }}
      >
        Cancel and return
      </button>
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl bg-canvas px-4 py-3">
      <p className="text-xs uppercase tracking-wide text-muted">{label}</p>
      <p className="mt-1 text-lg font-semibold">{value}</p>
    </div>
  );
}
