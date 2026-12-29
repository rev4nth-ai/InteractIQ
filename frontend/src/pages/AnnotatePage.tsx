import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError, getClip, getGroundTruth, getSession, saveGroundTruth } from "../api";
import { buttonClass, Empty, ErrorNote, inputClass, Panel, quietButton } from "../components/ui";
import { addTurn, clock, joinWithNext, moveEdge, notReady, parseClock, peaks, speakerChoices, speakerName, splitTurn, toCsv, type Turn } from "../lib/annotation";
import type { GroundTruthDoc, ReportPayload } from "../types";

const VIEW_S = 30;
const STEPS = 500;
const COLOURS = ["#e73072", "#1f7a5c", "#3157d5", "#8a5cd1", "#0f8a8a", "#a65b00"];
const colour = (id: string) => (id.startsWith("T") ? COLOURS[0] : /^S\d/.test(id) ? COLOURS[1 + ((Number(id.slice(1)) - 1) % 5)] : "#c9842a");
const typing = (target: EventTarget | null) => target instanceof HTMLElement && /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName);

/** Listen to a class and write down who speaks and what is said. The report itself never changes. */
export function AnnotatePage() {
  const { sessionId = "" } = useParams();
  const [title, setTitle] = useState("");
  const [doc, setDoc] = useState<GroundTruthDoc | null>(null);
  const [saved, setSaved] = useState<GroundTruthDoc | null | undefined>(undefined);
  const [evaluation, setEvaluation] = useState<ReportPayload["result"]["evaluation"] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);

  useEffect(() => {
    getSession(sessionId).then((session) => setTitle(session.title)).catch(() => undefined);
    getGroundTruth(sessionId)
      .then((body) => setSaved(body.draft ? null : body.ground_truth))
      .catch((err: unknown) => setError(err instanceof ApiError ? err.message : "Could not load the annotation."));
  }, [sessionId]);

  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const begin = (blank: boolean) => {
    getGroundTruth(sessionId, blank)
      .then((body) => setDoc({ ...body.ground_truth, turns: body.ground_truth.turns.filter((turn) => turn.speaker_id !== "silence") }))
      .catch((err: unknown) => setError(err instanceof ApiError ? err.message : "Could not start."));
  };
  const change = (part: Partial<GroundTruthDoc>) => {
    setDoc((current) => (current ? { ...current, ...part } : current));
    setDirty(true);
    setNotice(null);
  };
  const save = async (review_status: "draft" | "verified") => {
    if (!doc) return;
    const reason = review_status === "verified" ? notReady(doc) : null;
    if (reason) {
      setError(reason);
      return;
    }
    setError(null);
    try {
      const body = await saveGroundTruth(sessionId, { ...doc, review_status, annotation_version: "2.0" });
      setDoc({ ...body.ground_truth, turns: body.ground_truth.turns.filter((turn) => turn.speaker_id !== "silence") });
      setEvaluation(review_status === "verified" ? body.evaluation : null);
      setDirty(false);
      setNotice(review_status === "verified" ? "Saved as verified. The report now shows its accuracy." : "Draft saved. It does not change the report.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save. Export the annotation so nothing is lost.");
    }
  };

  const download = (name: string, text: string, type: string) => {
    const url = URL.createObjectURL(new Blob([text], { type }));
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-6">
      <div>
        <Link to={`/report/${sessionId}`} className="text-sm font-medium text-accent">
          Back to the report
        </Link>
        <h1 className="mt-1 text-3xl font-semibold">Annotate: {title || "class"}</h1>
        <p className="mt-1 max-w-3xl text-sm leading-6 text-muted">
          Your annotation is stored apart from the automated result and never changes it. Once verified, it is used to measure how accurate the report is.
        </p>
      </div>
      <ErrorNote message={error} />
      {notice ? <p role="status" className="rounded-2xl bg-emerald-50 px-4 py-3 text-sm text-emerald-800">{notice}</p> : null}

      {!doc && saved === undefined && !error ? <Empty>Loading…</Empty> : null}
      {!doc && saved !== undefined ? (
        <Panel title={saved ? "An annotation exists" : "How do you want to start?"}>
          <div className="space-y-4 text-sm leading-6">
            {saved ? (
              <p>
                {saved.annotator ? `By ${saved.annotator}. ` : ""}
                {saved.review_status === "verified" ? "It is verified." : "It is a draft."}
              </p>
            ) : null}
            <div className="flex flex-wrap gap-3">
              {saved ? (
                <button type="button" className={buttonClass} onClick={() => setDoc({ ...saved, turns: saved.turns.filter((turn) => turn.speaker_id !== "silence") })}>
                  Continue with it
                </button>
              ) : null}
              <button type="button" className={saved ? quietButton : buttonClass} onClick={() => begin(true)}>
                Start blank
              </button>
              {saved ? null : (
                <button type="button" className={quietButton} onClick={() => begin(false)}>
                  Start from the automated result
                </button>
              )}
            </div>
            <p className="text-muted">
              Starting blank gives the most honest accuracy figure. Starting from the automated result is faster, but people overlook speech that it missed, so the figure
              looks better than it is.
            </p>
          </div>
        </Panel>
      ) : null}

      {doc ? (
        <>
          <Panel title="About this annotation">
            <div className="grid gap-4 md:grid-cols-3">
              <label className="text-sm font-medium">
                Your name or initials
                <input value={doc.annotator ?? ""} maxLength={80} onChange={(event) => change({ annotator: event.target.value })} className={`mt-1 ${inputClass}`} />
              </label>
              <ClockField label="Checked from" value={doc.scope_start_s ?? 0} onChange={(value) => change({ scope_start_s: Math.min(value, doc.duration_s) })} />
              <ClockField label="Checked until" value={doc.scope_end_s ?? doc.duration_s} onChange={(value) => change({ scope_end_s: Math.min(value, doc.duration_s) })} />
            </div>
            <p className="mt-3 text-sm leading-6 text-muted">
              You do not have to do the whole class. Five complete minutes are worth more than fifty careless ones. Only the checked part is scored.
            </p>
          </Panel>
          <Editor sessionId={sessionId} doc={doc} onChange={change} onProblem={setError} />
          <Panel title="Finish">
            <div className="space-y-3 text-sm leading-6">
              <label className="flex items-start gap-3">
                <input type="checkbox" className="mt-1" checked={Boolean(doc.transcripts_reviewed)} onChange={(event) => change({ transcripts_reviewed: event.target.checked })} />
                <span>I listened to every turn in the checked part and corrected its words. This also scores the transcript.</span>
              </label>
              <label className="flex items-start gap-3">
                <input type="checkbox" className="mt-1" checked={Boolean(doc.questions_reviewed)} onChange={(event) => change({ questions_reviewed: event.target.checked })} />
                <span>I checked the list of questions in this part. This also scores question detection.</span>
              </label>
            </div>
            <div className="mt-5 flex flex-wrap gap-3">
              <button type="button" className={buttonClass} onClick={() => void save("verified")}>
                Save as verified
              </button>
              <button type="button" className={quietButton} onClick={() => void save("draft")}>
                Save draft{dirty ? " (unsaved changes)" : ""}
              </button>
              <button type="button" className={quietButton} onClick={() => download(`annotation-${sessionId}.json`, JSON.stringify(doc, null, 2), "application/json")}>
                Export JSON
              </button>
              <button type="button" className={quietButton} onClick={() => download(`annotation-${sessionId}.csv`, toCsv(doc), "text/csv")}>
                Export CSV
              </button>
              <label className={`${quietButton} cursor-pointer`}>
                Import JSON
                <input
                  type="file"
                  accept=".json,application/json"
                  className="sr-only"
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    event.target.value = "";
                    if (!file) return;
                    void file
                      .text()
                      .then((text) => {
                        const read = JSON.parse(text) as GroundTruthDoc;
                        if (!Array.isArray(read.turns)) throw new Error("no turns");
                        change({ ...read, recording_id: sessionId, duration_s: doc.duration_s, review_status: "draft" });
                      })
                      .catch(() => setError("That file is not an InteractIQ annotation."));
                  }}
                />
              </label>
            </div>
            {evaluation ? <Scores evaluation={evaluation} /> : null}
          </Panel>
        </>
      ) : null}
    </div>
  );
}

function Scores({ evaluation }: { evaluation: NonNullable<ReportPayload["result"]["evaluation"]> }) {
  const share = (value: number | null | undefined) => (value == null ? "—" : `${Math.round(value * 1000) / 10}%`);
  if (!evaluation.available) return <p className="mt-5 text-sm text-muted">{evaluation.reason}</p>;
  return (
    <div className="mt-5 rounded-2xl bg-canvas p-4 text-sm leading-6">
      <p className="font-medium">The automated result against your annotation</p>
      <p>
        Teacher speech recognised: {share(evaluation.roles?.teacher.found)}. Student speech recognised: {share(evaluation.roles?.student.found)}. Speech time wrong in any way:{" "}
        {share(evaluation.diarization?.der)}.
      </p>
      {(evaluation.warnings ?? []).map((text) => (
        <p key={text} className="text-muted">
          {text}
        </p>
      ))}
    </div>
  );
}

function ClockField({ label, value, onChange }: { label: string; value: number; onChange: (value: number) => void }) {
  const [text, setText] = useState(clock(value));
  useEffect(() => setText(clock(value)), [value]);
  const commit = () => {
    const read = parseClock(text);
    if (read === null) setText(clock(value));
    else onChange(read);
  };
  return (
    <label className="text-sm font-medium">
      {label}
      <input
        value={text}
        inputMode="decimal"
        onChange={(event) => setText(event.target.value)}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === "Enter") commit();
        }}
        className={`mt-1 ${inputClass}`}
      />
    </label>
  );
}

function Editor({
  sessionId,
  doc,
  onChange,
  onProblem,
}: {
  sessionId: string;
  doc: GroundTruthDoc;
  onChange: (part: Partial<GroundTruthDoc>) => void;
  onProblem: (message: string | null) => void;
}) {
  const [viewStart, setViewStart] = useState(() => Math.floor((doc.scope_start_s ?? 0) / VIEW_S) * VIEW_S);
  const [bars, setBars] = useState<number[]>([]);
  const [at, setAt] = useState(viewStart);
  const [playing, setPlaying] = useState(false);
  const [selected, setSelected] = useState<number | null>(null);
  const [drag, setDrag] = useState<{ from: number; to: number } | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const untilRef = useRef<number | null>(null);
  const viewEnd = Math.min(viewStart + VIEW_S, doc.duration_s);
  const turns = doc.turns;
  const choices = useMemo(() => speakerChoices(turns), [turns]);

  useEffect(() => {
    let current = true;
    let url = "";
    setBars([]);
    setPlaying(false);
    audioRef.current?.pause();
    getClip(sessionId, viewStart, viewEnd)
      .then(async (bytes) => {
        if (!current) return;
        url = URL.createObjectURL(new Blob([bytes], { type: "audio/wav" }));
        const audio = new Audio(url);
        audioRef.current = audio;
        const context = new OfflineAudioContext(1, 1, 16000);
        const sound = await context.decodeAudioData(bytes.slice(0));
        if (current) setBars(peaks(sound.getChannelData(0), Math.round((STEPS * (viewEnd - viewStart)) / VIEW_S)));
      })
      .catch((err: unknown) => {
        if (current) onProblem(err instanceof ApiError ? err.message : "This part of the recording could not be loaded.");
      });
    return () => {
      current = false;
      audioRef.current?.pause();
      if (url) URL.revokeObjectURL(url);
    };
  }, [sessionId, viewStart, viewEnd, onProblem]);

  useEffect(() => {
    if (!playing) return;
    let frame = 0;
    const tick = () => {
      const audio = audioRef.current;
      if (!audio) return;
      const now = viewStart + audio.currentTime;
      setAt(now);
      if (audio.ended || (untilRef.current !== null && now >= untilRef.current)) {
        audio.pause();
        untilRef.current = null;
        setPlaying(false);
        return;
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, viewStart]);

  const play = useCallback(
    (from: number, until: number | null = null) => {
      const audio = audioRef.current;
      if (!audio) return;
      audio.currentTime = Math.max(0, from - viewStart);
      untilRef.current = until;
      void audio.play().then(() => setPlaying(true)).catch(() => onProblem("The browser did not play the sound."));
    },
    [onProblem, viewStart],
  );
  const stop = useCallback(() => {
    audioRef.current?.pause();
    setPlaying(false);
  }, []);
  const setTurns = useCallback((next: Turn[]) => onChange({ turns: next }), [onChange]);
  const add = useCallback(
    (from: number, to: number, speaker = "T") => {
      const next = addTurn(turns, { start_s: from, end_s: to, speaker_id: speaker, transcript: "" });
      setTurns(next);
      setSelected(next.findIndex((turn) => Math.abs(turn.start_s - from) < 0.02));
    },
    [setTurns, turns],
  );

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (typing(event.target) || event.ctrlKey || event.metaKey || event.altKey) return;
      const turn = selected === null ? null : turns[selected];
      const key = event.key.toLowerCase();
      if (key === " ") playing ? stop() : play(at >= viewEnd - 0.05 ? viewStart : at);
      else if (key === "arrowleft") play(Math.max(viewStart, at - 2));
      else if (key === "arrowright") play(Math.min(viewEnd, at + 2));
      else if (key === "n") add(at, Math.min(at + 2, viewEnd));
      else if (key === "[" && turn) setTurns(moveEdge(turns, selected!, "start_s", at, doc.duration_s));
      else if (key === "]" && turn) setTurns(moveEdge(turns, selected!, "end_s", at, doc.duration_s));
      else if (key === "x") {
        const index = turns.findIndex((row) => row.start_s < at && row.end_s > at);
        if (index >= 0) setTurns(splitTurn(turns, index, at));
      } else if (key === "t" && turn) setTurns(turns.map((row, i) => (i === selected ? { ...row, speaker_id: "T" } : row)));
      else if (/^[1-9]$/.test(key) && turn) setTurns(turns.map((row, i) => (i === selected ? { ...row, speaker_id: `S${key}` } : row)));
      else return;
      event.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [add, at, doc.duration_s, play, playing, selected, setTurns, stop, turns, viewEnd, viewStart]);

  const visible = turns.map((turn, index) => ({ turn, index })).filter(({ turn }) => turn.end_s > viewStart && turn.start_s < viewEnd);
  const x = (time: number) => ((Math.min(Math.max(time, viewStart), viewStart + VIEW_S) - viewStart) / VIEW_S) * 1000;
  const timeAt = (event: React.PointerEvent<SVGSVGElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    return Math.min(viewEnd, Math.max(viewStart, viewStart + ((event.clientX - box.left) / box.width) * VIEW_S));
  };

  return (
    <Panel
      title={`${clock(viewStart)} to ${clock(viewEnd)}`}
      aside={
        <div className="flex gap-2">
          <button type="button" className={quietButton} disabled={viewStart <= 0} onClick={() => { setViewStart((v) => Math.max(0, v - VIEW_S)); setAt(Math.max(0, viewStart - VIEW_S)); setSelected(null); }}>
            Earlier
          </button>
          <button type="button" className={quietButton} disabled={viewEnd >= doc.duration_s} onClick={() => { setViewStart((v) => v + VIEW_S); setAt(viewStart + VIEW_S); setSelected(null); }}>
            Later
          </button>
        </div>
      }
    >
      <svg
        viewBox="0 0 1000 120"
        preserveAspectRatio="none"
        className="h-36 w-full touch-none rounded-xl border border-line bg-canvas"
        role="img"
        aria-label="Loudness of this part, with the marked turns below it"
        onPointerDown={(event) => {
          event.currentTarget.setPointerCapture(event.pointerId);
          const time = timeAt(event);
          setDrag({ from: time, to: time });
        }}
        onPointerMove={(event) => {
          if (drag) setDrag({ ...drag, to: timeAt(event) });
        }}
        onPointerUp={() => {
          if (!drag) return;
          const [from, to] = [Math.min(drag.from, drag.to), Math.max(drag.from, drag.to)];
          setDrag(null);
          if (to - from >= 0.2) {
            add(from, to);
            return;
          }
          setAt(from);
          if (audioRef.current) audioRef.current.currentTime = from - viewStart;
          const hit = turns.findIndex((turn) => turn.start_s <= from && turn.end_s > from);
          setSelected(hit >= 0 ? hit : null);
        }}
      >
        {bars.map((value, index) => (
          <rect key={index} x={(index / STEPS) * 1000} width={1.4} y={42 - value * 38} height={value * 76} fill="#8b95a7" />
        ))}
        {visible.map(({ turn, index }) => (
          <rect
            key={`${turn.start_s}-${index}`}
            x={x(turn.start_s)}
            width={Math.max(1, x(turn.end_s) - x(turn.start_s))}
            y={90}
            height={26}
            rx={3}
            fill={colour(turn.speaker_id)}
            opacity={selected === index ? 1 : 0.6}
            stroke={selected === index ? "#1b2434" : "none"}
            strokeWidth={2}
          />
        ))}
        {drag ? <rect x={x(Math.min(drag.from, drag.to))} width={Math.abs(x(drag.to) - x(drag.from))} y={0} height={120} fill="#3157d5" opacity={0.15} /> : null}
        <line x1={x(at)} x2={x(at)} y1={0} y2={120} stroke="#1b2434" strokeWidth={1.5} />
      </svg>
      <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
        <button type="button" className={buttonClass} onClick={() => (playing ? stop() : play(at >= viewEnd - 0.05 ? viewStart : at))}>
          {playing ? "Stop" : "Play"}
        </button>
        <span className="tabular-nums text-muted">{clock(at)}</span>
        <button type="button" className={quietButton} onClick={() => add(at, Math.min(at + 2, viewEnd))}>
          New turn here
        </button>
      </div>
      <details className="mt-3 text-sm leading-6 text-muted">
        <summary className="cursor-pointer">Drag over the picture to mark a turn. Keyboard shortcuts</summary>
        Space plays and stops. The arrow keys jump two seconds. N makes a new turn, X cuts a turn at the line, [ and ] move the start and end of the chosen turn to the
        line, T marks the teacher, and 1 to 9 mark a student.
      </details>

      <ul className="mt-5 space-y-3">
        {visible.length === 0 ? <Empty>Nothing is marked in this part. Unmarked time counts as silence.</Empty> : null}
        {visible.map(({ turn, index }) => (
          <li key={`${index}-${turn.start_s}`} className={`rounded-2xl border p-3 text-sm ${selected === index ? "border-accent" : "border-line"}`} onFocusCapture={() => setSelected(index)}>
            <div className="flex flex-wrap items-center gap-2">
              <button type="button" className={quietButton} aria-label={`Play the turn at ${clock(turn.start_s)}`} onClick={() => play(Math.max(viewStart, turn.start_s), Math.min(viewEnd, turn.end_s))}>
                Play
              </button>
              <TimeInput label="Start" value={turn.start_s} onChange={(value) => setTurns(moveEdge(turns, index, "start_s", value, doc.duration_s))} />
              <span className="text-muted">to</span>
              <TimeInput label="End" value={turn.end_s} onChange={(value) => setTurns(moveEdge(turns, index, "end_s", value, doc.duration_s))} />
              <select
                aria-label="Who speaks"
                value={turn.speaker_id}
                onChange={(event) => setTurns(turns.map((row, i) => (i === index ? { ...row, speaker_id: event.target.value } : row)))}
                className="rounded-xl border border-line bg-white px-3 py-2"
                style={{ borderLeft: `6px solid ${colour(turn.speaker_id)}` }}
              >
                {choices.map((id) => (
                  <option key={id} value={id}>
                    {speakerName(id)}
                  </option>
                ))}
              </select>
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={Boolean(turn.unintelligible)} onChange={(event) => setTurns(turns.map((row, i) => (i === index ? { ...row, unintelligible: event.target.checked } : row)))} />
                Words cannot be understood
              </label>
              <span className="ml-auto flex gap-3 text-xs font-medium text-muted">
                <button type="button" className="underline" disabled={!turns[index + 1]} onClick={() => setTurns(joinWithNext(turns, index))}>
                  Join with next
                </button>
                <button type="button" className="underline" onClick={() => { setTurns(turns.filter((_, i) => i !== index)); setSelected(null); }}>
                  Delete
                </button>
              </span>
            </div>
            <textarea
              aria-label={`Words of the turn at ${clock(turn.start_s)}`}
              rows={Math.min(6, 1 + Math.floor((turn.transcript ?? "").length / 110))}
              value={turn.transcript ?? ""}
              disabled={turn.unintelligible}
              onChange={(event) => setTurns(turns.map((row, i) => (i === index ? { ...row, transcript: event.target.value } : row)))}
              placeholder="What is said, word for word"
              className={`mt-2 ${inputClass}`}
            />
          </li>
        ))}
      </ul>
      <Questions doc={doc} from={viewStart} to={viewEnd} at={at} onChange={onChange} onPlay={play} />
    </Panel>
  );
}

function TimeInput({ label, value, onChange }: { label: string; value: number; onChange: (value: number) => void }) {
  const [text, setText] = useState(clock(value));
  useEffect(() => setText(clock(value)), [value]);
  const commit = () => {
    const read = parseClock(text);
    if (read === null) setText(clock(value));
    else onChange(read);
  };
  return (
    <input
      aria-label={label}
      value={text}
      onChange={(event) => setText(event.target.value)}
      onBlur={commit}
      onKeyDown={(event) => {
        if (event.key === "Enter") commit();
      }}
      className="w-24 rounded-xl border border-line px-2 py-2 tabular-nums"
    />
  );
}

/** The automated questions of this part, to confirm or reject, and a way to add missed ones. */
function Questions({
  doc,
  from,
  to,
  at,
  onChange,
  onPlay,
}: {
  doc: GroundTruthDoc;
  from: number;
  to: number;
  at: number;
  onChange: (part: Partial<GroundTruthDoc>) => void;
  onPlay: (from: number, until: number) => void;
}) {
  const questions = doc.questions ?? [];
  const visible = questions.map((question, index) => ({ question, index })).filter(({ question }) => question.start_s >= from && question.start_s < to);
  const set = (index: number, part: Partial<(typeof questions)[number]>) => onChange({ questions: questions.map((row, i) => (i === index ? { ...row, ...part } : row)) });
  return (
    <section className="mt-6 text-sm" aria-label="Questions">
      <h3 className="font-semibold">Questions in this part</h3>
      <ul className="mt-2 space-y-2">
        {visible.map(({ question, index }) => (
          <li key={index} className="flex flex-wrap items-center gap-3 rounded-2xl bg-canvas p-3">
            <button type="button" className={quietButton} aria-label={`Play the question at ${clock(question.start_s)}`} onClick={() => onPlay(question.start_s, Math.min(to, question.end_s + 0.5))}>
              Play
            </button>
            <input
              aria-label={`Text of the question at ${clock(question.start_s)}`}
              value={question.text}
              onChange={(event) => set(index, { text: event.target.value })}
              className={`${inputClass} max-w-md`}
            />
            <select aria-label="Is this a question?" value={question.question_status} onChange={(event) => set(index, { question_status: event.target.value })} className="rounded-xl border border-line bg-white px-3 py-2">
              <option value="predicted">Not checked</option>
              <option value="question">A real question</option>
              <option value="not_question">Not a question</option>
            </select>
          </li>
        ))}
      </ul>
      <button
        type="button"
        className={`mt-3 ${quietButton}`}
        onClick={() => {
          const turn = doc.turns.find((row) => row.start_s <= at && row.end_s >= at);
          onChange({ questions: [...questions, { start_s: at, end_s: Math.min(at + 2, doc.duration_s), speaker_id: turn?.speaker_id ?? "T", text: "", question_status: "question" }].sort((a, b) => a.start_s - b.start_s) });
        }}
      >
        Add a missed question at {clock(at)}
      </button>
    </section>
  );
}
