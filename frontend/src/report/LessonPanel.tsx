import { useEffect, useState } from "react";
import { ApiError, getLesson, saveLesson, type LessonPlan } from "../api";
import { ClipButton } from "../components/ClipButton";
import { buttonClass, ErrorNote, inputClass, quietButton } from "../components/ui";
import { formatClock, formatPct, formatSeconds } from "../lib/format";
import type { Session } from "../types";
import { Card, ChartCard, smallButton, type Lesson } from "./parts";

const lines = (text: string) => text.split("\n").map((item) => item.trim()).filter(Boolean);
const NAMES = [
  ["on_topic", "On-topic"],
  ["related", "Related"],
  ["off_topic", "Off-topic"],
  ["unclear", "Unclear"],
] as const;

export function LessonPanel({ sessionId, session, lesson, onChanged }: { sessionId: string; session: Session; lesson: Lesson; onChanged: () => Promise<void> }) {
  const [editing, setEditing] = useState(false);
  const [comparing, setComparing] = useState(false);
  const configured = lesson.has_lesson_context;

  // The comparison by meaning runs in the background after the plan was saved.
  useEffect(() => {
    if (!comparing) return;
    const timer = window.setInterval(() => {
      getLesson(sessionId)
        .then((answer) => {
          if (answer.comparing_meaning) return;
          setComparing(false);
          void onChanged();
        })
        .catch(() => setComparing(false));
    }, 5000);
    return () => window.clearInterval(timer);
  }, [comparing, sessionId, onChanged]);

  return (
    <ChartCard title="Lesson relevance">
      {configured ? <p className="mb-3 text-sm leading-6 text-muted">{lesson.disclaimer}</p> : null}
      {configured ? (
        <Scores lesson={lesson} sessionId={sessionId} />
      ) : (
        <div className="rounded-xl bg-canvas px-4 py-3 text-sm leading-6">
          <p className="font-medium">Lesson objectives not configured</p>
          <p className="mt-1 text-muted">There is nothing to compare this class with, so no relevance is shown. That does not mean the class was off topic.</p>
          {lesson.frequent_terms?.length ? <p className="mt-2 text-muted">Said often in this class: {lesson.frequent_terms.map((row) => `${row.term} (${row.times})`).join(", ")}.</p> : null}
        </div>
      )}
      {comparing ? (
        <p role="status" className="mt-3 text-sm text-muted">
          The numbers above compare words. A comparison by meaning is running and will be added when it is ready.
        </p>
      ) : null}
      {session.can_edit ? (
        editing ? (
          <PlanForm
            sessionId={sessionId}
            session={session}
            terms={lesson.frequent_terms?.map((row) => row.term) ?? []}
            onCancel={() => setEditing(false)}
            onSaved={async (running) => {
              await onChanged();
              setEditing(false);
              setComparing(running);
            }}
          />
        ) : (
          <button type="button" className={`no-print mt-4 ${configured ? smallButton : buttonClass}`} onClick={() => setEditing(true)}>
            {configured ? "Change the lesson plan" : "Add the lesson plan"}
          </button>
        )
      ) : null}
    </ChartCard>
  );
}

function Scores({ lesson, sessionId }: { lesson: Lesson; sessionId: string }) {
  const shares = lesson.shares_pct;
  return (
    <div className="space-y-5 text-sm leading-6">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        <Card label="Lesson relevance" value={lesson.lesson_relevance_pct != null ? `${lesson.lesson_relevance_pct}%` : "—"} hint={lesson.definitions?.relevance} />
        {NAMES.map(([key, name]) => (
          <Card
            key={key}
            label={name}
            value={shares?.[key] != null ? formatPct(shares[key]) : formatSeconds(lesson[`${key}_s`])}
            hint={lesson.definitions?.[key]}
          />
        ))}
        <Card label="Concept coverage" value={lesson.concept_coverage_pct != null ? `${lesson.concept_coverage_pct}%` : "—"} hint={lesson.definitions?.coverage} />
      </div>
      <p className="text-xs text-muted">
        {lesson.definitions?.whole} {lesson.judged_speech_s != null ? `Here that is ${formatSeconds(lesson.judged_speech_s)}.` : ""}{" "}
        {lesson.method === "words_and_meaning" ? "Words and meaning were compared." : "Only words were compared, so other ways to say the same thing can count as off-topic."}
      </p>
      {lesson.concept_evidence?.length ? (
        <div>
          <h3 className="mb-2 font-medium">Planned concepts</h3>
          <ul className="space-y-3">
            {lesson.concept_evidence.map((row) => (
              <li key={row.concept} className="rounded-xl bg-canvas px-4 py-3">
                <p className="font-medium">
                  {row.concept}{" "}
                  <span className="font-normal text-muted">
                    {row.turns
                      ? `${Object.entries(row.levels).filter(([, yes]) => yes).map(([key]) => lesson.level_text?.[key] ?? key).join(" · ")}`
                      : row.similar_at_s?.length
                        ? `not heard by name. Something similar may come up at ${row.similar_at_s.map(formatClock).join(", ")}`
                        : "not heard"}
                  </span>
                </p>
                {row.turns ? (
                  <p className="text-xs text-muted">
                    In {row.turns} turns, about {formatSeconds(row.speech_s, 0)} of speech; {row.question_count} {row.question_count === 1 ? "question names" : "questions name"} it.
                  </p>
                ) : null}
                <Quotes sessionId={sessionId} quotes={row.quotes} />
              </li>
            ))}
          </ul>
          <p className="mt-2 text-xs text-muted">Hearing a concept, even from a student, does not show that anybody understood it.</p>
        </div>
      ) : null}
      {lesson.objective_coverage?.length ? (
        <div>
          <h3 className="mb-2 font-medium">Objectives</h3>
          <ul className="space-y-3">
            {lesson.objective_coverage.map((row) => (
              <li key={row.objective} className="rounded-xl bg-canvas px-4 py-3">
                <p className="font-medium">
                  {row.objective} <span className="font-normal text-muted">({row.mentioned ? "came up" : "not detected"})</span>
                </p>
                <Quotes sessionId={sessionId} quotes={row.evidence ?? []} />
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <details>
        <summary className="cursor-pointer text-muted">How each part of the class was sorted</summary>
        <ul className="mt-2 max-h-96 space-y-2 overflow-auto">
          {(lesson.segments ?? [])
            .filter((segment) => segment.text && segment.label !== "unclear")
            .slice(0, 200)
            .map((segment) => (
              <li key={`${segment.start_s}-${segment.label}`} className="rounded-xl bg-canvas px-4 py-3">
                <p className="font-medium">
                  {formatClock(segment.start_s)} · {segment.label.replace("_", " ")}
                </p>
                <p className="mt-1">{segment.text}</p>
                <p className="mt-1 text-muted">{segment.evidence}</p>
              </li>
            ))}
        </ul>
      </details>
    </div>
  );
}

function Quotes({ sessionId, quotes }: { sessionId: string; quotes: Array<{ start_s: number; role?: string | null; text: string; why?: string }> }) {
  if (!quotes.length) return null;
  return (
    <ul className="mt-2 space-y-1.5">
      {quotes.map((quote) => (
        <li key={quote.start_s} className="flex gap-2">
          <ClipButton sessionId={sessionId} start={quote.start_s} end={quote.start_s + 15} label={`the class at ${formatClock(quote.start_s)}`} />
          <span>
            <span className="text-muted">
              {formatClock(quote.start_s)}
              {quote.role ? ` · ${quote.role}` : ""}:
            </span>{" "}
            {quote.text}
          </span>
        </li>
      ))}
    </ul>
  );
}

function PlanForm({ sessionId, session, terms, onCancel, onSaved }: { sessionId: string; session: Session; terms: string[]; onCancel: () => void; onSaved: (comparing: boolean) => Promise<void> }) {
  const [subject, setSubject] = useState(session.subject ?? "");
  const [title, setTitle] = useState(session.lesson_title ?? "");
  const [topic, setTopic] = useState(session.topic ?? "");
  const [objectives, setObjectives] = useState((session.learning_objectives ?? []).join("\n"));
  const [concepts, setConcepts] = useState((session.key_concepts ?? []).join("\n"));
  const [notes, setNotes] = useState(session.syllabus_text ?? "");
  const [problem, setProblem] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const chosen = new Set(lines(concepts).map((item) => item.toLowerCase()));

  return (
    <form
      className="no-print mt-4 grid gap-3 text-sm md:grid-cols-3"
      onSubmit={(event) => {
        event.preventDefault();
        setSaving(true);
        setProblem(null);
        const plan: LessonPlan = { subject, lesson_title: title, topic, learning_objectives: lines(objectives), key_concepts: lines(concepts), syllabus_text: notes };
        saveLesson(sessionId, plan)
          .then((answer) => onSaved(answer.comparing_meaning))
          .catch((err: unknown) => {
            setProblem(err instanceof ApiError ? err.message : "Could not save the lesson plan.");
            setSaving(false);
          });
      }}
    >
      <Field label="Subject">
        <input aria-label="Subject" maxLength={120} className={inputClass} value={subject} onChange={(event) => setSubject(event.target.value)} />
      </Field>
      <Field label="Lesson title">
        <input aria-label="Lesson title" maxLength={160} className={inputClass} value={title} onChange={(event) => setTitle(event.target.value)} />
      </Field>
      <Field label="Topic">
        <input aria-label="Topic" maxLength={160} className={inputClass} value={topic} onChange={(event) => setTopic(event.target.value)} />
      </Field>
      <Field label="Objectives, one per line">
        <textarea aria-label="Objectives, one per line" className={`${inputClass} min-h-28`} value={objectives} onChange={(event) => setObjectives(event.target.value)} />
      </Field>
      <Field label="Key concepts, one per line">
        <textarea aria-label="Key concepts, one per line" className={`${inputClass} min-h-28`} value={concepts} onChange={(event) => setConcepts(event.target.value)} />
      </Field>
      <Field label="Syllabus or teaching notes">
        <textarea aria-label="Syllabus or teaching notes" maxLength={8000} className={`${inputClass} min-h-28`} value={notes} onChange={(event) => setNotes(event.target.value)} />
      </Field>
      {terms.length ? (
        <p className="flex flex-wrap items-center gap-2 text-xs text-muted md:col-span-3">
          Said often. Add only what you had planned:
          {terms.filter((term) => !chosen.has(term.toLowerCase())).map((term) => (
            <button key={term} type="button" className="rounded-full border border-line bg-white px-3 py-1" onClick={() => setConcepts([...lines(concepts), term].join("\n"))}>
              + {term}
            </button>
          ))}
        </p>
      ) : null}
      <div className="flex flex-wrap items-center gap-3 md:col-span-3">
        <button type="submit" className={buttonClass} disabled={saving}>
          {saving ? "Saving…" : "Save and compare"}
        </button>
        <button type="button" className={quietButton} onClick={onCancel}>
          Cancel
        </button>
        <ErrorNote message={problem} />
      </div>
    </form>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-muted">{label}</span>
      {children}
    </label>
  );
}
