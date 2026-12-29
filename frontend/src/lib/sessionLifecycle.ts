export type ClassLifecycle =
  | "READY"
  | "PERMISSION_REQUESTED"
  | "ARMED"
  | "RECORDING"
  | "FINALIZING"
  | "UPLOADING"
  | "ANALYZING"
  | "REPORT_READY";

const NEXT: Record<ClassLifecycle, ClassLifecycle[]> = {
  READY: ["PERMISSION_REQUESTED"],
  PERMISSION_REQUESTED: ["ARMED", "READY"],
  ARMED: ["RECORDING", "FINALIZING"],
  RECORDING: ["FINALIZING"],
  FINALIZING: ["UPLOADING", "READY"],
  UPLOADING: ["ANALYZING", "READY"],
  ANALYZING: ["REPORT_READY", "READY"],
  REPORT_READY: ["READY"],
};

export function canTransition(from: ClassLifecycle, to: ClassLifecycle): boolean {
  return NEXT[from].includes(to);
}

export function transition(from: ClassLifecycle, to: ClassLifecycle): ClassLifecycle {
  if (!canTransition(from, to)) {
    throw new Error(`Invalid class transition ${from} -> ${to}`);
  }
  return to;
}

export const LIFECYCLE_LABELS: Record<ClassLifecycle, string> = {
  READY: "Ready",
  PERMISSION_REQUESTED: "Requesting permissions",
  ARMED: "Armed — waiting for class audio",
  RECORDING: "Recording",
  FINALIZING: "Finalizing",
  UPLOADING: "Uploading",
  ANALYZING: "Analyzing",
  REPORT_READY: "Report ready",
};
