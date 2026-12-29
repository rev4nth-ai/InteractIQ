import { useCallback, useEffect, useRef, useState } from "react";
import {
  browserSupportsCapture,
  createStopGuard,
  extensionForMime,
  pickRecorderMimeType,
  recordingIsSubmittable,
  streamHasLiveAudio,
  type FinalizeReason,
  type StopGuard,
} from "../lib/recordingMachine";
import { clearChunks, rememberActive, saveChunks } from "../lib/recordingStore";

export type CaptureSource = "display" | "microphone";
export type RecorderPhase =
  | "idle"
  | "requesting"
  | "needs_microphone"
  | "recording"
  | "paused"
  | "finalizing"
  | "ready"
  | "error";

export interface RecorderResult {
  blob: Blob;
  mimeType: string;
  filename: string;
  durationMs: number;
  source: CaptureSource;
  reason: FinalizeReason;
}

interface Options {
  sessionId: string;
  title: string;
  onFinalized: (result: RecorderResult) => void;
}

export function useClassRecorder({ sessionId, title, onFinalized }: Options) {
  const [phase, setPhase] = useState<RecorderPhase>("idle");
  const [error, setError] = useState<string | null>(null);
  const [elapsedMs, setElapsedMs] = useState(0);
  const [audioOk, setAudioOk] = useState(false);
  const [shareOk, setShareOk] = useState(false);
  const [source, setSource] = useState<CaptureSource>("display");
  const [analyser, setAnalyser] = useState<AnalyserNode | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const guardRef = useRef<StopGuard>(createStopGuard());
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const displayStreamRef = useRef<MediaStream | null>(null);
  const audioStreamRef = useRef<MediaStream | null>(null);
  const audioContextRef = useRef<AudioContext | null>(null);
  const startedAtRef = useRef<number>(0);
  const pausedAccumRef = useRef<number>(0);
  const pauseStartedRef = useRef<number | null>(null);
  const tickRef = useRef<number | null>(null);
  const sourceRef = useRef<CaptureSource>("display");
  const mimeRef = useRef<string>("audio/webm");
  const onFinalizedRef = useRef(onFinalized);
  onFinalizedRef.current = onFinalized;

  const stopTracks = (stream: MediaStream | null) => {
    stream?.getTracks().forEach((track) => track.stop());
  };

  const cleanupMedia = useCallback(() => {
    if (tickRef.current) window.clearInterval(tickRef.current);
    tickRef.current = null;
    stopTracks(displayStreamRef.current);
    stopTracks(audioStreamRef.current);
    displayStreamRef.current = null;
    audioStreamRef.current = null;
    void audioContextRef.current?.close();
    audioContextRef.current = null;
    setAnalyser(null);
  }, []);

  const elapsedNow = () => {
    const pausedExtra =
      pauseStartedRef.current != null ? Date.now() - pauseStartedRef.current : 0;
    return Math.max(0, Date.now() - startedAtRef.current - pausedAccumRef.current - pausedExtra);
  };

  const finalize = useCallback(
    async (reason: FinalizeReason) => {
      if (!guardRef.current.tryBeginFinalize(reason)) return;
      setPhase("finalizing");
      const recorder = recorderRef.current;
      const durationMs = elapsedNow();

      const blob = await new Promise<Blob>((resolve) => {
        if (!recorder || recorder.state === "inactive") {
          resolve(new Blob(chunksRef.current, { type: mimeRef.current }));
          return;
        }
        recorder.onstop = () => {
          resolve(new Blob(chunksRef.current, { type: mimeRef.current }));
        };
        try {
          recorder.stop();
        } catch {
          resolve(new Blob(chunksRef.current, { type: mimeRef.current }));
        }
      });

      cleanupMedia();
      setShareOk(false);
      setAudioOk(false);

      if (!recordingIsSubmittable(blob.size, durationMs)) {
        setPhase("error");
        setError(
          blob.size === 0
            ? "The recording is empty. No audio chunks were captured."
            : "The recording is too short to analyze.",
        );
        return;
      }

      const result: RecorderResult = {
        blob,
        mimeType: mimeRef.current,
        filename: `class-recording.${extensionForMime(mimeRef.current)}`,
        durationMs,
        source: sourceRef.current,
        reason,
      };
      setPhase("ready");
      onFinalizedRef.current(result);
    },
    [cleanupMedia],
  );

  const attachLevelMeter = (stream: MediaStream) => {
    const context = new AudioContext();
    const sourceNode = context.createMediaStreamSource(stream);
    const node = context.createAnalyser();
    node.fftSize = 2048;
    sourceNode.connect(node);
    audioContextRef.current = context;
    setAnalyser(node);
  };

  const beginRecorder = (audioStream: MediaStream, captureSource: CaptureSource) => {
    const mimeType = pickRecorderMimeType();
    mimeRef.current = mimeType || "audio/webm";
    const recorder = mimeType
      ? new MediaRecorder(audioStream, { mimeType })
      : new MediaRecorder(audioStream);
    recorderRef.current = recorder;
    chunksRef.current = [];
    recorder.ondataavailable = (event) => {
      if (event.data && event.data.size > 0) {
        chunksRef.current.push(event.data);
        void saveChunks(sessionId, chunksRef.current);
      }
    };
    recorder.start(1000);
    startedAtRef.current = Date.now();
    pausedAccumRef.current = 0;
    pauseStartedRef.current = null;
    sourceRef.current = captureSource;
    setSource(captureSource);
    setAudioOk(true);
    setPhase("recording");
    rememberActive({ sessionId, title, phase: "recording" });
    tickRef.current = window.setInterval(() => setElapsedMs(elapsedNow()), 250);

    audioStream.getAudioTracks().forEach((track) => {
      track.onended = () => {
        void finalize("audio_ended");
      };
    });
  };

  const startDisplayCapture = useCallback(async () => {
    const support = browserSupportsCapture();
    if (!support.ok) {
      setPhase("error");
      setError(support.reason ?? "This browser cannot record.");
      return;
    }
    guardRef.current = createStopGuard();
    setError(null);
    setNotice(null);
    setPhase("requesting");
    try {
      const display = await navigator.mediaDevices.getDisplayMedia({
        video: true,
        audio: true,
      });
      displayStreamRef.current = display;
      setShareOk(true);
      display.getVideoTracks().forEach((track) => {
        track.onended = () => {
          void finalize("share_ended");
        };
      });

      if (!streamHasLiveAudio(display)) {
        setPhase("needs_microphone");
        setNotice(
          "Screen sharing started, but this source did not provide an audio track. InteractIQ will not record silent video. Share a browser tab with audio, or continue with the microphone.",
        );
        return;
      }

      const audioOnly = new MediaStream(display.getAudioTracks());
      audioStreamRef.current = audioOnly;
      attachLevelMeter(audioOnly);
      beginRecorder(audioOnly, "display");
    } catch (err) {
      cleanupMedia();
      setShareOk(false);
      setPhase("error");
      const name = err instanceof DOMException ? err.name : "";
      if (name === "NotAllowedError") {
        setError("Screen sharing was denied. Recording cannot start without your permission.");
      } else if (name === "NotFoundError" || name === "NotSupportedError") {
        setError("This browser could not start screen sharing. Use a current Chrome or Edge window, or record with the microphone.");
      } else if (name === "AbortError") {
        setError("Screen sharing was cancelled before recording started.");
      } else {
        setError("Could not start screen sharing. Try again or use the microphone fallback.");
      }
    }
  }, [cleanupMedia, finalize, sessionId, title]);

  const startMicrophoneFallback = useCallback(async () => {
    setError(null);
    setPhase("requesting");
    try {
      const mic = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
      if (!streamHasLiveAudio(mic)) {
        stopTracks(mic);
        throw new Error("Microphone stream has no audio track.");
      }
      audioStreamRef.current = mic;
      attachLevelMeter(mic);
      beginRecorder(mic, "microphone");
      setNotice("Recording microphone audio. Shared-screen system audio was not available.");
    } catch (err) {
      setPhase("needs_microphone");
      const name = err instanceof DOMException ? err.name : "";
      setError(
        name === "NotAllowedError"
          ? "Microphone permission was denied. InteractIQ cannot analyze a class without audio."
          : "Could not start the microphone fallback.",
      );
    }
  }, [sessionId, title]);

  const pause = () => {
    const recorder = recorderRef.current;
    if (!recorder || recorder.state !== "recording") return;
    recorder.pause();
    pauseStartedRef.current = Date.now();
    setPhase("paused");
  };

  const resume = () => {
    const recorder = recorderRef.current;
    if (!recorder || recorder.state !== "paused") return;
    if (pauseStartedRef.current != null) {
      pausedAccumRef.current += Date.now() - pauseStartedRef.current;
    }
    pauseStartedRef.current = null;
    recorder.resume();
    setPhase("recording");
  };

  const stop = () => {
    void finalize("manual_stop");
  };

  useEffect(() => {
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      if (phase === "recording" || phase === "paused" || phase === "finalizing") {
        event.preventDefault();
        event.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [phase]);

  useEffect(() => {
    return () => {
      if (!guardRef.current.finalized) {
        cleanupMedia();
      }
    };
  }, [cleanupMedia]);

  const discardLocal = async () => {
    await clearChunks(sessionId);
  };

  return {
    phase,
    error,
    notice,
    elapsedMs,
    audioOk,
    shareOk,
    source,
    analyser,
    startDisplayCapture,
    startMicrophoneFallback,
    pause,
    resume,
    stop,
    discardLocal,
  };
}
