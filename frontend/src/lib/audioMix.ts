export interface MixLevels {
  micRms: number;
  meetRms: number;
  micAvailable: boolean;
  meetAvailable: boolean;
}

export interface MixGains {
  micGain: number;
  meetGain: number;
  reason: string;
}

const ACTIVITY_RMS = 0.012;

export function hasAudioActivity(levels: MixLevels): boolean {
  return (
    (levels.micAvailable && levels.micRms >= ACTIVITY_RMS) ||
    (levels.meetAvailable && levels.meetRms >= ACTIVITY_RMS)
  );
}

/**
 * Conservative dual-source gains.
 * Meet tab audio is the far-end classroom mix. The teacher microphone is added
 * at full-ish level only when the Meet track is quiet, because the teacher is
 * usually absent from their own Meet playback. When both are loud, the mic is
 * ducked so speaker bleed and any self-echo are not counted twice.
 */
export function chooseMixGains(levels: MixLevels): MixGains {
  const micOn = levels.micAvailable;
  const meetOn = levels.meetAvailable;
  if (micOn && !meetOn) {
    return { micGain: 0.9, meetGain: 0, reason: "microphone_only" };
  }
  if (meetOn && !micOn) {
    return { micGain: 0, meetGain: 0.92, reason: "meet_only" };
  }
  if (!micOn && !meetOn) {
    return { micGain: 0, meetGain: 0, reason: "no_source" };
  }

  const meetActive = levels.meetRms >= ACTIVITY_RMS;
  const micActive = levels.micRms >= ACTIVITY_RMS;
  if (micActive && !meetActive) {
    return { micGain: 0.86, meetGain: 0.35, reason: "teacher_local_speech" };
  }
  if (meetActive && !micActive) {
    return { micGain: 0.12, meetGain: 0.92, reason: "remote_speech" };
  }
  if (meetActive && micActive) {
    return { micGain: 0.28, meetGain: 0.9, reason: "both_active_ducked_mic" };
  }
  return { micGain: 0.4, meetGain: 0.55, reason: "quiet_room" };
}

export function softClipSample(sample: number, ceiling = 0.89): number {
  let value = sample;
  if (sample > ceiling) {
    const extra = sample - ceiling;
    value = ceiling + extra / (1 + extra * 8);
  } else if (sample < -ceiling) {
    const extra = -ceiling - sample;
    value = -(ceiling + extra / (1 + extra * 8));
  }
  return Math.max(-0.98, Math.min(0.98, value));
}

export function clippingFraction(samples: ArrayLike<number>, threshold = 0.99): number {
  if (!samples.length) return 0;
  let clipped = 0;
  for (let i = 0; i < samples.length; i += 1) {
    if (Math.abs(samples[i]) >= threshold) clipped += 1;
  }
  return clipped / samples.length;
}

export function mixSample(mic: number, meet: number, gains: MixGains): number {
  return softClipSample(mic * gains.micGain + meet * gains.meetGain);
}

export function rms(samples: ArrayLike<number>): number {
  if (!samples.length) return 0;
  let sum = 0;
  for (let i = 0; i < samples.length; i += 1) sum += samples[i] * samples[i];
  return Math.sqrt(sum / samples.length);
}
