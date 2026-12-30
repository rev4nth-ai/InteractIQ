import type { Speaker, TimelineTurn, Word } from "../types";

const REACH_S = 1;

/**
 * Give every word to exactly one turn: the one that holds its middle, or the nearest within a
 * second. At an edge, a turn of the word's own speaker wins. The server uses the same rule.
 */
export function wordsByTurn(turns: TimelineTurn[], words: Word[]): Word[][] {
  const groups: Word[][] = turns.map(() => []);
  let from = 0;
  for (const word of [...words].sort((a, b) => a.start_s - b.start_s)) {
    const middle = (word.start_s + Math.max(word.end_s, word.start_s)) / 2;
    while (from < turns.length && turns[from].end_s < middle - REACH_S) from += 1;
    let best = -1;
    let bestScore = Infinity;
    for (let i = from; i < turns.length && turns[i].start_s <= middle + REACH_S; i += 1) {
      const outside = Math.max(turns[i].start_s - middle, middle - turns[i].end_s, 0);
      const score = outside - (turns[i].speaker_id === word.speaker_id ? 0.3 : 0);
      if (outside <= REACH_S && score < bestScore) {
        best = i;
        bestScore = score;
      }
    }
    if (best >= 0) groups[best].push(word);
  }
  return groups;
}

export interface TranscriptTurn {
  start: number;
  end: number;
  speakerId: string;
  role: string;
  text: string;
  review: boolean;
}

/** The transcript as people read it: a pause does not start a new entry, another voice does. */
export function transcriptTurns(timeline: TimelineTurn[], words: Word[]): TranscriptTurn[] {
  const speech = timeline.filter((turn) => turn.role !== "silence");
  const groups = wordsByTurn(speech, words);
  const out: TranscriptTurn[] = [];
  speech.forEach((turn, index) => {
    const text = groups[index].map((word) => word.text).join(" ");
    const review = !text || turn.certainty === "weak" || groups[index].some((word) => word.speaker_id === "UNKNOWN" || word.role === "unknown");
    const last = out[out.length - 1];
    if (last && last.speakerId === (turn.speaker_id ?? "—") && turn.end_s - last.start <= 60) {
      last.end = turn.end_s;
      last.text = [last.text, text].filter(Boolean).join(" ");
      last.review = last.review || (review && Boolean(text));
    } else {
      out.push({ start: turn.start_s, end: turn.end_s, speakerId: turn.speaker_id ?? "—", role: turn.role, text, review });
    }
  });
  return out;
}

/** The longest unbroken stretch of each voice, up to ten seconds, to recognise it by ear. */
export function voiceSamples(speakers: Speaker[], timeline: TimelineTurn[]): Array<{ speaker: Speaker; start: number; end: number }> {
  return speakers.flatMap((speaker) => {
    const own = timeline.filter((turn) => turn.speaker_id === speaker.speaker_id && turn.role !== "silence");
    if (own.length === 0) return [];
    const longest = own.reduce((a, b) => (b.end_s - b.start_s > a.end_s - a.start_s ? b : a));
    return [{ speaker, start: longest.start_s, end: Math.min(longest.end_s, longest.start_s + 10) }];
  });
}
