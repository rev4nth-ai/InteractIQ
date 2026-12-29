import { describe, expect, it } from "vitest";
import {
  createStopGuard,
  recordingIsSubmittable,
  streamHasLiveAudio,
} from "./recordingMachine";

describe("duplicate stop prevention", () => {
  it("allows the first finalize and ignores later stop events", () => {
    const guard = createStopGuard();
    expect(guard.tryBeginFinalize("manual_stop")).toBe(true);
    expect(guard.tryBeginFinalize("share_ended")).toBe(false);
    expect(guard.tryBeginFinalize("audio_ended")).toBe(false);
    expect(guard.finalized).toBe(true);
    expect(guard.reason).toBe("manual_stop");
  });

  it("treats browser stop-sharing as the first finalize when it happens first", () => {
    const guard = createStopGuard();
    expect(guard.tryBeginFinalize("share_ended")).toBe(true);
    expect(guard.tryBeginFinalize("manual_stop")).toBe(false);
    expect(guard.reason).toBe("share_ended");
  });
});

describe("upload triggering", () => {
  it("rejects empty or too-short recordings", () => {
    expect(recordingIsSubmittable(0, 5000)).toBe(false);
    expect(recordingIsSubmittable(1200, 200)).toBe(false);
  });

  it("accepts a recording with bytes and enough duration", () => {
    expect(recordingIsSubmittable(2048, 1500)).toBe(true);
  });
});

describe("audio track inspection", () => {
  it("detects a live audio track and ignores a video-only stream", () => {
    const audio = {
      getAudioTracks: () => [{ readyState: "live" }],
    } as unknown as MediaStream;
    const videoOnly = {
      getAudioTracks: () => [],
    } as unknown as MediaStream;
    expect(streamHasLiveAudio(audio)).toBe(true);
    expect(streamHasLiveAudio(videoOnly)).toBe(false);
  });
});
