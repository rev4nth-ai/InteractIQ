import { FormEvent, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Mic, MonitorUp, ShieldCheck } from "lucide-react";
import { ApiError, createSession, health } from "../api";
import { browserSupportsCapture } from "../lib/recordingMachine";
import { readActive } from "../lib/recordingStore";

export function NewSessionPage() {
  const navigate = useNavigate();
  const [title, setTitle] = useState("");
  const [backend, setBackend] = useState<"checking" | "ok" | "down">("checking");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const support = browserSupportsCapture();
  const recovered = readActive();

  useEffect(() => {
    health()
      .then(() => setBackend("ok"))
      .catch(() => setBackend("down"));
  }, []);

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    if (!support.ok) {
      setError(support.reason ?? "This browser cannot record a class.");
      return;
    }
    if (backend !== "ok") {
      setError("InteractIQ backend is unavailable. Start the API before recording.");
      return;
    }
    setBusy(true);
    try {
      const session = await createSession(title.trim() || "Untitled class", { consent_recording: true });
      navigate(`/record/${session.session_id}`, { state: { autostart: true, title: session.title } });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create the class session.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid gap-6 lg:grid-cols-[1.4fr_0.8fr]">
      <section className="rounded-2xl border border-line bg-panel p-6 shadow-sm md:p-8">
        <p className="text-sm font-medium text-accent">New Class Session</p>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight">Share the class, then get the report</h1>
        <p className="mt-3 max-w-2xl text-muted">
          Start a session, share a screen, window, or browser tab with audio, and stop when the class ends.
          InteractIQ uploads the recording and opens the analytics report automatically.
        </p>

        {recovered ? (
          <div className="mt-5 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
            A previous session was interrupted.{" "}
            <button
              type="button"
              className="font-semibold underline"
              onClick={() => navigate(`/record/${recovered.sessionId}`)}
            >
              Recover {recovered.title}
            </button>
          </div>
        ) : null}

        <form className="mt-8 space-y-5" onSubmit={onSubmit}>
          <label className="block">
            <span className="mb-2 block text-sm font-medium">Session title</span>
            <input
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              placeholder="Period 3 science discussion"
              className="w-full rounded-xl border border-line bg-white px-4 py-3 text-base"
              maxLength={160}
            />
          </label>

          <fieldset className="rounded-xl border border-line p-4">
            <legend className="px-1 text-sm font-medium">Recording source</legend>
            <div className="mt-2 flex items-start gap-3">
              <MonitorUp className="mt-0.5 text-accent" size={18} aria-hidden />
              <div>
                <p className="font-medium">Screen, window, or browser tab</p>
                <p className="text-sm text-muted">
                  Audio is requested with the share prompt. Some windows do not provide system audio.
                </p>
              </div>
            </div>
            <div className="mt-3 flex items-start gap-3 text-sm text-muted">
              <Mic size={18} aria-hidden />
              Microphone fallback is offered only if the shared source has no audio track.
            </div>
          </fieldset>

          {error ? (
            <p className="rounded-xl bg-red-50 px-4 py-3 text-sm text-danger" role="alert">
              {error}
            </p>
          ) : null}

          <button
            type="submit"
            disabled={busy || backend === "checking"}
            className="inline-flex w-full items-center justify-center rounded-xl bg-accent px-5 py-3 text-base font-semibold text-white disabled:opacity-60 md:w-auto"
          >
            {busy ? "Preparing session…" : "Share Screen & Start Recording"}
          </button>
        </form>
      </section>

      <aside className="space-y-4">
        <div className="rounded-2xl border border-line bg-panel p-5">
          <div className="flex items-center gap-2 font-medium">
            <ShieldCheck size={18} className="text-accent" aria-hidden />
            Privacy
          </div>
          <p className="mt-3 text-sm leading-6 text-muted">
            Classroom recordings can include children. Audio stays on this computer. InteractIQ does not
            upload recordings to an external speech service. Delete a session from History to remove its
            recording and report.
          </p>
        </div>
        <div className="rounded-2xl border border-line bg-panel p-5 text-sm">
          <p className="font-medium">Backend</p>
          <p className="mt-2 text-muted">
            {backend === "checking" && "Checking local API…"}
            {backend === "ok" && "Local API is ready. Analysis uses the CPU Nano pipeline."}
            {backend === "down" && "Local API is not reachable on this machine."}
          </p>
        </div>
      </aside>
    </div>
  );
}
