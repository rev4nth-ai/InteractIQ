export type FinalizeReason =
  | "manual_stop"
  | "share_ended"
  | "audio_ended"
  | "recovered";

export interface StopGuard {
  finalized: boolean;
  reason: FinalizeReason | null;
  tryBeginFinalize: (reason: FinalizeReason) => boolean;
}

export function createStopGuard(): StopGuard {
  let finalized = false;
  let reason: FinalizeReason | null = null;
  return {
    get finalized() {
      return finalized;
    },
    get reason() {
      return reason;
    },
    tryBeginFinalize(nextReason: FinalizeReason) {
      if (finalized) return false;
      finalized = true;
      reason = nextReason;
      return true;
    },
  };
}

export function recordingIsSubmittable(byteLength: number, durationMs: number): boolean {
  return byteLength > 0 && durationMs >= 800;
}

export function pickRecorderMimeType(): string | undefined {
  if (typeof MediaRecorder === "undefined") return undefined;
  const candidates = [
    "audio/webm;codecs=opus",
    "audio/webm",
    "audio/ogg;codecs=opus",
    "audio/mp4",
  ];
  return candidates.find((type) => MediaRecorder.isTypeSupported(type));
}

export function extensionForMime(mime: string | undefined): string {
  if (!mime) return "webm";
  if (mime.includes("ogg")) return "ogg";
  if (mime.includes("mp4")) return "mp4";
  if (mime.includes("wav")) return "wav";
  return "webm";
}

export function browserSupportsCapture(): { ok: boolean; reason?: string } {
  if (typeof window === "undefined") {
    return { ok: false, reason: "This page must run in a browser." };
  }
  if (!navigator.mediaDevices?.getDisplayMedia) {
    return {
      ok: false,
      reason: "This browser cannot share a screen, window, or tab.",
    };
  }
  if (typeof MediaRecorder === "undefined") {
    return { ok: false, reason: "This browser cannot record audio with MediaRecorder." };
  }
  return { ok: true };
}

export function streamHasLiveAudio(stream: MediaStream): boolean {
  return stream.getAudioTracks().some((track) => track.readyState === "live");
}
