import type { GroundTruthDoc } from "../types";

export type Turn = GroundTruthDoc["turns"][number];

export const SPECIAL: Record<string, string> = {
  OVERLAP: "Several people at once",
  UNKNOWN: "Cannot tell who",
};

const round = (value: number) => Math.round(value * 100) / 100;

/** 75.25 becomes "1:15.25". */
export function clock(seconds: number): string {
  const safe = Math.max(0, seconds);
  const minutes = Math.floor(safe / 60);
  return `${minutes}:${(safe - minutes * 60).toFixed(2).padStart(5, "0")}`;
}

/** Accepts "75.25", "1:15.25", and "0:01:15". Returns null for anything else. */
export function parseClock(text: string): number | null {
  const parts = text.trim().replace(",", ".").split(":");
  if (parts.length > 3 || parts.some((part) => !/^\d+(\.\d+)?$/.test(part))) return null;
  return round(parts.reduce((total, part) => total * 60 + Number(part), 0));
}

const ordered = (turns: Turn[]) => [...turns].sort((a, b) => a.start_s - b.start_s);

/** Add a turn. Neighbours give way, because two turns cannot hold the same moment. */
export function addTurn(turns: Turn[], turn: Turn): Turn[] {
  const start = round(turn.start_s);
  const end = round(turn.end_s);
  if (end - start < 0.05) return turns;
  const kept = turns.flatMap((row) => {
    if (row.end_s <= start || row.start_s >= end) return [row];
    const pieces: Turn[] = [];
    if (row.start_s < start - 0.05) pieces.push({ ...row, end_s: start });
    if (row.end_s > end + 0.05) pieces.push({ ...row, start_s: end, transcript: pieces.length ? "" : row.transcript });
    return pieces;
  });
  return ordered([...kept, { ...turn, start_s: start, end_s: end }]);
}

/** Cut a turn in two. The words are shared out by time and can be corrected afterwards. */
export function splitTurn(turns: Turn[], index: number, at: number): Turn[] {
  const row = turns[index];
  if (!row || at <= row.start_s + 0.05 || at >= row.end_s - 0.05) return turns;
  const words = (row.transcript ?? "").split(/\s+/).filter(Boolean);
  const cut = Math.round((words.length * (at - row.start_s)) / (row.end_s - row.start_s));
  return [
    ...turns.slice(0, index),
    { ...row, end_s: round(at), transcript: words.slice(0, cut).join(" ") },
    { ...row, start_s: round(at), transcript: words.slice(cut).join(" ") },
    ...turns.slice(index + 1),
  ];
}

export function joinWithNext(turns: Turn[], index: number): Turn[] {
  const [row, next] = [turns[index], turns[index + 1]];
  if (!row || !next) return turns;
  const joined = { ...row, end_s: next.end_s, transcript: [row.transcript, next.transcript].filter(Boolean).join(" ") };
  return [...turns.slice(0, index), joined, ...turns.slice(index + 2)];
}

/** Move an edge without crossing a neighbour. */
export function moveEdge(turns: Turn[], index: number, edge: "start_s" | "end_s", to: number, duration: number): Turn[] {
  const row = turns[index];
  if (!row) return turns;
  const low = edge === "start_s" ? (turns[index - 1]?.end_s ?? 0) : row.start_s + 0.05;
  const high = edge === "start_s" ? row.end_s - 0.05 : (turns[index + 1]?.start_s ?? duration);
  const value = round(Math.min(Math.max(to, low), high));
  return turns.map((other, at) => (at === index ? { ...other, [edge]: value } : other));
}

export function speakerChoices(turns: Turn[]): string[] {
  const highest = turns.reduce((best, turn) => Math.max(best, Number(/^S(\d+)$/.exec(turn.speaker_id)?.[1] ?? 0)), 0);
  return ["T", ...Array.from({ length: Math.max(4, highest + 1) }, (_, i) => `S${i + 1}`), "OVERLAP", "UNKNOWN"];
}

export const speakerName = (id: string) => SPECIAL[id] ?? (id === "T" ? "Teacher" : id.startsWith("T") ? `Teacher ${id.slice(1)}` : `Student ${id.slice(1)}`);

/** Why an annotation cannot be marked as verified yet, or null. */
export function notReady(doc: GroundTruthDoc): string | null {
  if (!doc.annotator?.trim()) return "Enter your name or initials.";
  const from = doc.scope_start_s ?? 0;
  const to = doc.scope_end_s ?? doc.duration_s;
  if (!(from < to)) return "The checked part must end after it starts.";
  if (!doc.turns.some((turn) => !SPECIAL[turn.speaker_id] && turn.speaker_id !== "silence" && turn.end_s > from && turn.start_s < to)) return "Mark at least one turn of the teacher or a student.";
  return null;
}

const quote = (value: unknown) => {
  const text = String(value ?? "");
  const safe = /^[=+\-@\t]/.test(text) ? `'${text}` : text;
  return /[",\n]/.test(safe) ? `"${safe.replaceAll('"', '""')}"` : safe;
};

export function toCsv(doc: GroundTruthDoc): string {
  const rows = doc.turns
    .filter((turn) => turn.speaker_id !== "silence")
    .map((turn) => [turn.start_s, turn.end_s, turn.speaker_id, turn.unintelligible ? "yes" : "", turn.transcript ?? ""].map(quote).join(","));
  return `\ufeffstart_s,end_s,speaker,unintelligible,transcript\n${rows.join("\n")}\n`;
}

/** Loudness of the clip in steps, for drawing. */
export function peaks(samples: Float32Array, steps: number): number[] {
  const size = Math.max(1, Math.floor(samples.length / steps));
  const out: number[] = [];
  for (let at = 0; at + size <= samples.length && out.length < steps; at += size) {
    let top = 0;
    for (let i = at; i < at + size; i += 4) top = Math.max(top, Math.abs(samples[i]));
    out.push(top);
  }
  const loudest = Math.max(0.02, ...out);
  // A square root lifts quiet students so that they can be seen next to the teacher.
  return out.map((value) => Math.sqrt(value / loudest));
}
