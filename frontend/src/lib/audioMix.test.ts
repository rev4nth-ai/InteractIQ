import { describe, expect, it } from "vitest";
import {
  chooseMixGains,
  clippingFraction,
  hasAudioActivity,
  mixSample,
  softClipSample,
} from "./audioMix";
import { canTransition, transition } from "./sessionLifecycle";

describe("dual-source mix gains", () => {
  it("does not add microphone audio when only the Meet tab is live", () => {
    const gains = chooseMixGains({
      micRms: 0,
      meetRms: 0.08,
      micAvailable: false,
      meetAvailable: true,
    });
    expect(gains.micGain).toBe(0);
    expect(gains.meetGain).toBeGreaterThan(0.8);
  });

  it("ducks the microphone when both sources are loud", () => {
    const gains = chooseMixGains({
      micRms: 0.09,
      meetRms: 0.08,
      micAvailable: true,
      meetAvailable: true,
    });
    expect(gains.reason).toBe("both_active_ducked_mic");
    expect(gains.micGain).toBeLessThan(0.4);
    expect(gains.meetGain).toBeGreaterThan(gains.micGain);
  });

  it("keeps the teacher microphone prominent when Meet audio is quiet", () => {
    const gains = chooseMixGains({
      micRms: 0.07,
      meetRms: 0.002,
      micAvailable: true,
      meetAvailable: true,
    });
    expect(gains.reason).toBe("teacher_local_speech");
    expect(gains.micGain).toBeGreaterThan(0.7);
  });

  it("soft-clips a summed sample instead of hard clipping", () => {
    const mixed = mixSample(0.9, 0.9, { micGain: 0.9, meetGain: 0.9, reason: "test" });
    expect(Math.abs(mixed)).toBeLessThan(1);
    expect(softClipSample(1.4)).toBeLessThan(1.1);
  });

  it("detects clipping and audio activity", () => {
    expect(clippingFraction([0.1, 0.995, -0.2])).toBeCloseTo(1 / 3);
    expect(
      hasAudioActivity({
        micRms: 0.02,
        meetRms: 0,
        micAvailable: true,
        meetAvailable: true,
      }),
    ).toBe(true);
  });
});

describe("class lifecycle", () => {
  it("does not start recording before permissions are granted", () => {
    expect(canTransition("READY", "RECORDING")).toBe(false);
    expect(transition("READY", "PERMISSION_REQUESTED")).toBe("PERMISSION_REQUESTED");
    expect(transition("PERMISSION_REQUESTED", "ARMED")).toBe("ARMED");
    expect(transition("ARMED", "RECORDING")).toBe("RECORDING");
  });

  it("rejects a second finalize path through the lifecycle", () => {
    expect(canTransition("FINALIZING", "FINALIZING")).toBe(false);
    expect(transition("RECORDING", "FINALIZING")).toBe("FINALIZING");
    expect(transition("FINALIZING", "UPLOADING")).toBe("UPLOADING");
    expect(transition("UPLOADING", "ANALYZING")).toBe("ANALYZING");
    expect(transition("ANALYZING", "REPORT_READY")).toBe("REPORT_READY");
  });
});
