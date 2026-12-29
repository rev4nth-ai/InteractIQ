import {
  chooseMixGains,
  hasAudioActivity,
  rms,
  type MixGains,
} from "./audioMix";
import {
  createStopGuard,
  extensionForMime,
  pickRecorderMimeType,
  recordingIsSubmittable,
  streamHasLiveAudio,
  type FinalizeReason,
  type StopGuard,
} from "./recordingMachine";
import { clearChunks, saveChunks } from "./recordingStore";
import {
  transition,
  type ClassLifecycle,
} from "./sessionLifecycle";

const NO_BACKUP = "This browser cannot keep a backup of the recording. Do not close this page before the upload is done.";

export interface CaptureDiagnostics {
  micDetected: boolean;
  meetAudioDetected: boolean;
  micLevel: number;
  meetLevel: number;
  mixedLevel: number;
  gains: MixGains;
  durationMs: number;
  warnings: string[];
}

export interface CaptureResult {
  blob: Blob;
  micBlob: Blob | null;
  mimeType: string;
  filename: string;
  durationMs: number;
  reason: FinalizeReason;
  diagnostics: CaptureDiagnostics;
}

export interface CaptureSnapshot {
  sessionId: string;
  lifecycle: ClassLifecycle;
  error: string | null;
  notice: string | null;
  diagnostics: CaptureDiagnostics;
  paused: boolean;
}

type Listener = (snapshot: CaptureSnapshot) => void;

const INACTIVITY_MS = 10 * 60 * 1000;

class ClassCaptureController {
  private listeners = new Set<Listener>();
  private lifecycle: ClassLifecycle = "READY";
  private error: string | null = null;
  private notice: string | null = null;
  private paused = false;
  private guard: StopGuard = createStopGuard();
  private sessionId = "";
  private display: MediaStream | null = null;
  private mic: MediaStream | null = null;
  private context: AudioContext | null = null;
  private micAnalyser: AnalyserNode | null = null;
  private meetAnalyser: AnalyserNode | null = null;
  private mixedAnalyser: AnalyserNode | null = null;
  private micGain: GainNode | null = null;
  private meetGain: GainNode | null = null;
  private mixedDest: MediaStreamAudioDestinationNode | null = null;
  private recorder: MediaRecorder | null = null;
  private micRecorder: MediaRecorder | null = null;
  private chunks: Blob[] = [];
  private micChunks: Blob[] = [];
  private mime = "audio/webm";
  private startedAt = 0;
  private pausedAccum = 0;
  private pauseStarted: number | null = null;
  private lastActivityAt = 0;
  private tick: number | null = null;
  private gains: MixGains = { micGain: 0, meetGain: 0, reason: "idle" };
  private onFinalized: ((result: CaptureResult) => void) | null = null;
  private warnings: string[] = [];
  private mixMic = true;
  private wakeLock: WakeLockSentinel | null = null;

  subscribe(listener: Listener): () => void {
    this.listeners.add(listener);
    listener(this.snapshot());
    return () => this.listeners.delete(listener);
  }

  snapshot(): CaptureSnapshot {
    return {
      sessionId: this.sessionId,
      lifecycle: this.lifecycle,
      error: this.error,
      notice: this.notice,
      diagnostics: this.diagnostics(),
      paused: this.paused,
    };
  }

  setFinalizedHandler(handler: ((result: CaptureResult) => void) | null) {
    this.onFinalized = handler;
  }

  async listMicrophones(): Promise<MediaDeviceInfo[]> {
    if (!navigator.mediaDevices?.enumerateDevices) return [];
    const devices = await navigator.mediaDevices.enumerateDevices();
    return devices.filter((device) => device.kind === "audioinput");
  }

  async startMonitoring(
    sessionId: string,
    deviceId?: string,
    options?: { surface?: "browser" | "window" | "monitor"; label?: string },
  ): Promise<void> {
    if (this.lifecycle !== "READY" && this.lifecycle !== "PERMISSION_REQUESTED") {
      this.resetLocal();
    }
    this.sessionId = sessionId;
    this.error = null;
    this.notice = null;
    this.warnings = [];
    this.guard = createStopGuard();
    this.setLifecycle("PERMISSION_REQUESTED");
    const surface = options?.surface ?? "browser";
    const label = options?.label ?? "meeting";

    try {
      this.display = await navigator.mediaDevices.getDisplayMedia({
        video: { displaySurface: surface },
        audio: true,
        preferCurrentTab: false,
        selfBrowserSurface: "exclude",
        surfaceSwitching: "include",
        systemAudio: "include",
      } as DisplayMediaStreamOptions);
    } catch (err) {
      this.failPermission(err, `${label} sharing`);
      return;
    }

    this.display.getVideoTracks().forEach((track) => {
      track.onended = () => {
        void this.finalize("share_ended");
      };
    });

    if (!streamHasLiveAudio(this.display)) {
      this.warnings.push(
        "The shared source did not provide meeting audio. Share the meeting browser tab and enable tab audio. Window or screen sharing often omits audio on some browsers.",
      );
    }

    try {
      this.mic = await navigator.mediaDevices.getUserMedia({
        audio: {
          deviceId: deviceId ? { exact: deviceId } : undefined,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: false,
        },
        video: false,
      });
    } catch (err) {
      const name = err instanceof DOMException ? err.name : "";
      this.warnings.push(
        name === "NotAllowedError"
          ? "Microphone permission was denied. Remote class audio can still be captured from the shared meeting source if that track exists."
          : "The teacher microphone could not be opened.",
      );
      this.mic = null;
    }

    if (!streamHasLiveAudio(this.display) && !(this.mic && streamHasLiveAudio(this.mic))) {
      this.cleanupMedia();
      this.error =
        "No usable audio source was granted. InteractIQ needs the shared meeting audio, the teacher microphone, or both.";
      this.setLifecycle("READY");
      return;
    }

    this.mic?.getAudioTracks().forEach((track) => {
      track.onended = () => {
        this.warnings.push("The teacher microphone disconnected.");
        this.emit();
      };
    });
    this.display.getAudioTracks().forEach((track) => {
      track.onended = () => {
        void this.finalize("audio_ended");
      };
    });

    await this.arm("Permissions are granted. Recording starts when class audio is detected. Switch to the meeting and begin the lesson.");
  }

  private async arm(notice: string) {
    await this.buildMixer();
    void this.keepAwake();
    this.notice = notice;
    this.setLifecycle("ARMED");
    this.lastActivityAt = Date.now();
    this.tick = window.setInterval(() => this.onTick(), 200);
  }

  /**
   * Record a room with a microphone. A second microphone near the teacher is optional. It is
   * kept apart, so it helps to recognise the teacher without making students quieter.
   */
  async startRoom(sessionId: string, roomDeviceId?: string, teacherDeviceId?: string): Promise<void> {
    if (this.lifecycle !== "READY") return;
    this.sessionId = sessionId;
    this.error = null;
    this.notice = null;
    this.warnings = [];
    this.guard = createStopGuard();
    this.setLifecycle("PERMISSION_REQUESTED");
    // Browser voice filters treat distant students as noise, so a room is recorded without them.
    const open = (deviceId?: string) =>
      navigator.mediaDevices.getUserMedia({
        audio: {
          deviceId: deviceId ? { exact: deviceId } : undefined,
          echoCancellation: false,
          noiseSuppression: false,
          autoGainControl: false,
        },
        video: false,
      });
    try {
      this.display = await open(roomDeviceId);
    } catch (err) {
      this.failPermission(err, "The classroom microphone");
      return;
    }
    this.mic = null;
    if (teacherDeviceId && teacherDeviceId !== roomDeviceId) {
      try {
        this.mic = await open(teacherDeviceId);
      } catch {
        this.warnings.push("The teacher microphone could not be opened. The class is recorded without it.");
      }
    }
    this.mixMic = false;
    this.display.getAudioTracks().forEach((track) => {
      track.onended = () => {
        void this.finalize("audio_ended");
      };
    });
    await this.arm("The microphone is on. Recording starts when it hears the class.");
  }

  /** Stop and forget the recording. Nothing is uploaded. */
  async discard(): Promise<void> {
    this.onFinalized = null;
    const sessionId = this.sessionId;
    for (const recorder of [this.recorder, this.micRecorder]) {
      if (recorder && recorder.state !== "inactive") {
        recorder.ondataavailable = null;
        recorder.stop();
      }
    }
    this.chunks = [];
    this.micChunks = [];
    this.resetLocal();
    if (sessionId) await clearChunks(sessionId);
  }

  /** A locked screen can stop a recording, so ask the device to stay awake. */
  private async keepAwake() {
    try {
      this.wakeLock = (await navigator.wakeLock?.request("screen")) ?? null;
    } catch {
      this.wakeLock = null;
    }
  }

  pause() {
    if (this.lifecycle !== "RECORDING" || this.paused) return;
    this.recorder?.pause();
    this.micRecorder?.pause();
    this.pauseStarted = Date.now();
    this.paused = true;
    this.emit();
  }

  resume() {
    if (!this.paused) return;
    if (this.pauseStarted != null) this.pausedAccum += Date.now() - this.pauseStarted;
    this.pauseStarted = null;
    this.recorder?.resume();
    this.micRecorder?.resume();
    this.paused = false;
    this.emit();
  }

  endClass() {
    void this.finalize("manual_stop");
  }

  async finalize(reason: FinalizeReason): Promise<void> {
    if (this.lifecycle === "READY" || this.lifecycle === "PERMISSION_REQUESTED") {
      this.cleanupMedia();
      this.setLifecycle("READY");
      return;
    }
    if (!this.guard.tryBeginFinalize(reason)) return;
    if (this.lifecycle === "ARMED") {
      this.setLifecycle("FINALIZING");
    } else if (this.lifecycle === "RECORDING") {
      this.setLifecycle("FINALIZING");
    }

    const durationMs = this.elapsed();
    const blob = await this.stopRecorder(this.recorder, this.chunks);
    const micBlob = this.micRecorder ? await this.stopRecorder(this.micRecorder, this.micChunks) : null;
    const diagnostics = { ...this.diagnostics(), durationMs };
    this.cleanupMedia();

    if (!recordingIsSubmittable(blob.size, durationMs)) {
      this.error =
        blob.size === 0
          ? "The recording is empty. No class audio was captured."
          : "The recording is too short to analyze.";
      this.setLifecycle("READY");
      return;
    }

    const result: CaptureResult = {
      blob,
      micBlob: micBlob && micBlob.size > 0 ? micBlob : null,
      mimeType: this.mime,
      filename: `class-recording.${extensionForMime(this.mime)}`,
      durationMs,
      reason,
      diagnostics,
    };
    this.onFinalized?.(result);
  }

  markUploading() {
    if (this.lifecycle === "FINALIZING") this.setLifecycle("UPLOADING");
  }

  markAnalyzing() {
    if (this.lifecycle === "UPLOADING") this.setLifecycle("ANALYZING");
  }

  markReady() {
    this.resetLocal();
  }

  private async buildMixer() {
    const context = new AudioContext();
    this.context = context;
    const mixer = context.createGain();
    mixer.gain.value = 1;
    const compressor = context.createDynamicsCompressor();
    compressor.threshold.value = -8;
    compressor.knee.value = 12;
    compressor.ratio.value = 4;
    compressor.attack.value = 0.003;
    compressor.release.value = 0.18;

    this.mixedDest = context.createMediaStreamDestination();
    this.mixedAnalyser = context.createAnalyser();
    this.mixedAnalyser.fftSize = 2048;

    if (this.mic && streamHasLiveAudio(this.mic)) {
      const micSource = context.createMediaStreamSource(this.mic);
      this.micGain = context.createGain();
      this.micGain.gain.value = 0.4;
      this.micAnalyser = context.createAnalyser();
      this.micAnalyser.fftSize = 2048;
      micSource.connect(this.micAnalyser);
      micSource.connect(this.micGain);
      if (this.mixMic) this.micGain.connect(mixer);
    }

    if (this.display && streamHasLiveAudio(this.display)) {
      const meetStream = new MediaStream(this.display.getAudioTracks());
      const meetSource = context.createMediaStreamSource(meetStream);
      this.meetGain = context.createGain();
      this.meetGain.gain.value = 0.9;
      this.meetAnalyser = context.createAnalyser();
      this.meetAnalyser.fftSize = 2048;
      meetSource.connect(this.meetAnalyser);
      meetSource.connect(this.meetGain);
      this.meetGain.connect(mixer);
    }

    mixer.connect(compressor);
    compressor.connect(this.mixedAnalyser);
    compressor.connect(this.mixedDest);
    // Do not connect the mix to context.destination. Playing it back would create a feedback loop.
  }

  private beginRecording() {
    if (!this.mixedDest || this.lifecycle !== "ARMED") return;
    const mimeType = pickRecorderMimeType();
    this.mime = mimeType || "audio/webm";
    this.recorder = mimeType
      ? new MediaRecorder(this.mixedDest.stream, { mimeType })
      : new MediaRecorder(this.mixedDest.stream);
    this.chunks = [];
    this.recorder.ondataavailable = (event) => {
      if (event.data?.size) {
        this.chunks.push(event.data);
        void saveChunks(this.sessionId, this.chunks).catch(() => {
          if (this.warnings.includes(NO_BACKUP)) return;
          this.warnings.push(NO_BACKUP);
          this.emit();
        });
      }
    };
    if (this.mic && streamHasLiveAudio(this.mic)) {
      this.micRecorder = mimeType
        ? new MediaRecorder(this.mic, { mimeType })
        : new MediaRecorder(this.mic);
      this.micChunks = [];
      this.micRecorder.ondataavailable = (event) => {
        if (event.data?.size) this.micChunks.push(event.data);
      };
    }
    // Both start together, so the server can compare them moment by moment.
    void clearChunks(this.sessionId)
      .catch(() => undefined)
      .then(() => {
        for (const each of [this.recorder, this.micRecorder]) if (each?.state === "inactive") each.start(1000);
      });

    this.startedAt = Date.now();
    this.pausedAccum = 0;
    this.setLifecycle("RECORDING");
  }

  private onTick() {
    const micLevel = this.level(this.micAnalyser);
    const meetLevel = this.level(this.meetAnalyser);
    this.gains = chooseMixGains({
      micRms: micLevel,
      meetRms: meetLevel,
      micAvailable: this.mixMic && Boolean(this.micAnalyser),
      meetAvailable: Boolean(this.meetAnalyser),
    });
    if (this.micGain) this.micGain.gain.value = this.gains.micGain;
    if (this.meetGain) this.meetGain.gain.value = this.gains.meetGain;

    const active = hasAudioActivity({
      micRms: micLevel,
      meetRms: meetLevel,
      micAvailable: Boolean(this.micAnalyser),
      meetAvailable: Boolean(this.meetAnalyser),
    });
    if (active) this.lastActivityAt = Date.now();

    if (this.lifecycle === "ARMED" && active) {
      this.beginRecording();
    }

    if (
      this.lifecycle === "RECORDING" &&
      !this.paused &&
      Date.now() - this.lastActivityAt > INACTIVITY_MS
    ) {
      this.notice = "No class audio was detected for 10 minutes. The session was finalized.";
      void this.finalize("manual_stop");
      return;
    }
    this.emit();
  }

  private diagnostics(): CaptureDiagnostics {
    return {
      micDetected: Boolean(this.micAnalyser),
      meetAudioDetected: Boolean(this.meetAnalyser),
      micLevel: this.level(this.micAnalyser),
      meetLevel: this.level(this.meetAnalyser),
      mixedLevel: this.level(this.mixedAnalyser),
      gains: this.gains,
      durationMs: this.lifecycle === "RECORDING" || this.paused ? this.elapsed() : 0,
      warnings: [...this.warnings],
    };
  }

  private level(analyser: AnalyserNode | null): number {
    if (!analyser) return 0;
    const data = new Float32Array(analyser.fftSize);
    analyser.getFloatTimeDomainData(data);
    return rms(data);
  }

  private elapsed(): number {
    if (!this.startedAt) return 0;
    const pausedExtra = this.pauseStarted != null ? Date.now() - this.pauseStarted : 0;
    return Math.max(0, Date.now() - this.startedAt - this.pausedAccum - pausedExtra);
  }

  private async stopRecorder(recorder: MediaRecorder | null, chunks: Blob[]): Promise<Blob> {
    if (!recorder || recorder.state === "inactive") {
      return new Blob(chunks, { type: this.mime });
    }
    return new Promise((resolve) => {
      recorder.onstop = () => resolve(new Blob(chunks, { type: this.mime }));
      try {
        recorder.stop();
      } catch {
        resolve(new Blob(chunks, { type: this.mime }));
      }
    });
  }

  private failPermission(err: unknown, label: string) {
    this.cleanupMedia();
    const name = err instanceof DOMException ? err.name : "";
    if (name === "NotAllowedError") {
      this.error = `${label} was denied. InteractIQ cannot start monitoring without the browser permission prompt.`;
    } else if (name === "AbortError") {
      this.error = `${label} was cancelled before monitoring started.`;
    } else {
      this.error = `${label} could not start. Use current Chrome or Edge and grant the permission prompts.`;
    }
    this.setLifecycle("READY");
  }

  private cleanupMedia() {
    if (this.tick) window.clearInterval(this.tick);
    this.tick = null;
    this.display?.getTracks().forEach((track) => track.stop());
    this.mic?.getTracks().forEach((track) => track.stop());
    this.display = null;
    this.mic = null;
    void this.context?.close();
    this.context = null;
    this.micAnalyser = null;
    this.meetAnalyser = null;
    this.mixedAnalyser = null;
    this.recorder = null;
    this.micRecorder = null;
    this.paused = false;
    this.mixMic = true;
    void this.wakeLock?.release().catch(() => undefined);
    this.wakeLock = null;
  }

  private resetLocal() {
    this.cleanupMedia();
    this.lifecycle = "READY";
    this.error = null;
    this.notice = null;
    this.warnings = [];
    this.emit();
  }

  private setLifecycle(next: ClassLifecycle) {
    if (this.lifecycle !== next) {
      try {
        this.lifecycle = transition(this.lifecycle, next);
      } catch {
        this.lifecycle = next;
      }
    }
    this.emit();
  }

  private emit() {
    const snap = this.snapshot();
    this.listeners.forEach((listener) => listener(snap));
  }
}

export const classCapture = new ClassCaptureController();
