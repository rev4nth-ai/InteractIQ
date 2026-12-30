import { useMemo, useState } from "react";
import { ClipButton } from "../components/ClipButton";
import { formatClock } from "../lib/format";
import { transcriptTurns, type TranscriptTurn } from "../lib/turns";
import type { AnalyticsResult } from "../types";
import { ChartCard, smallButton, type Correct, type NameOf } from "./parts";

export function TranscriptPanel({ sessionId, result, nameOf, correct }: { sessionId: string; result: AnalyticsResult; nameOf: NameOf; correct: Correct }) {
  const turns = useMemo(() => transcriptTurns(result.timeline, result.words), [result]);
  const [editing, setEditing] = useState<number | null>(null);
  return (
    <ChartCard title="Transcript with timestamps">
      <div className="max-h-[28rem] space-y-3 overflow-auto pr-2">
        {turns.map((turn) => (
          <article key={`${turn.start}-${turn.speakerId}`} className="rounded-xl bg-canvas px-4 py-3">
            <p className="flex items-center gap-3 text-xs font-semibold text-muted">
              <ClipButton sessionId={sessionId} start={turn.start - 0.3} end={turn.end + 0.3} label={`the class at ${formatClock(turn.start)}`} />
              {formatClock(turn.start)} · {nameOf(turn.speakerId)}
              {turn.review ? " · check this part" : ""}
              <button type="button" className={`no-print ${smallButton}`} aria-label={`Correct the turn at ${formatClock(turn.start)}`} onClick={() => setEditing(editing === turn.start ? null : turn.start)}>
                Correct
              </button>
            </p>
            {editing === turn.start ? (
              <TurnEditor
                turn={turn}
                result={result}
                nameOf={nameOf}
                onSave={(items) => {
                  setEditing(null);
                  if (items.length) correct(items);
                }}
              />
            ) : (
              <p className="mt-1 text-sm leading-6">{turn.text || "Speech was heard, but no words were understood."}</p>
            )}
          </article>
        ))}
      </div>
    </ChartCard>
  );
}

function TurnEditor({ turn, result, nameOf, onSave }: { turn: TranscriptTurn; result: AnalyticsResult; nameOf: NameOf; onSave: (items: Array<Record<string, string | number>>) => void }) {
  const [voice, setVoice] = useState(turn.speakerId);
  const [text, setText] = useState(turn.text);
  const used = result.speakers.map((speaker) => speaker.speaker_id);
  const next = `S${Math.max(0, ...used.map((id) => Number(/^S(\d+)$/.exec(id)?.[1] ?? 0))) + 1}`;
  const span = { start_s: turn.start, end_s: turn.end };
  return (
    <div className="no-print mt-3 space-y-3 text-sm">
      <textarea aria-label="What was said" className="min-h-20 w-full rounded-xl border border-line bg-white px-3 py-2" value={text} onChange={(event) => setText(event.target.value)} />
      <div className="flex flex-wrap items-center gap-3">
        <select aria-label="Who spoke" className="rounded-xl border border-line px-3 py-2" value={voice} onChange={(event) => setVoice(event.target.value)}>
          {used.map((id) => (
            <option key={id} value={id}>
              {nameOf(id)}
            </option>
          ))}
          <option value={next}>A new student ({next})</option>
          <option value="OVERLAP">Two people at once</option>
          <option value="UNKNOWN">Cannot tell</option>
        </select>
        <button
          type="button"
          className="rounded-xl bg-accent px-4 py-2 font-semibold text-white"
          onClick={() =>
            onSave([
              ...(text.trim() !== turn.text.trim() ? [{ action: "edit_text", ...span, text: text.trim() }] : []),
              ...(voice !== turn.speakerId ? [{ action: "reassign_turn", ...span, speaker_id: voice }] : []),
            ])
          }
        >
          Save this turn
        </button>
      </div>
    </div>
  );
}
