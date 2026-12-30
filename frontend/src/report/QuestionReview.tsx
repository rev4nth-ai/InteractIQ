import { useState } from "react";
import { ClipButton } from "../components/ClipButton";
import { formatClock } from "../lib/format";
import type { Question } from "../types";
import { ChartCard, smallButton, type Correct, type NameOf, type Participation } from "./parts";

export const PURPOSES: Record<string, string> = {
  teacher_knowledge_check: "Checks a fact or an answer",
  teacher_conceptual: "Asks why, how, or to use an idea",
  teacher_clarification: "Asks a student to say more or repeat",
  teacher_rhetorical: "Expects no answer",
  student_clarification: "Wants something explained or confirmed",
  student_conceptual: "Asks why, how, or what if",
  student_discussion: "Puts a point to the class",
  administrative: "Running the class, not the lesson",
  uncertain: "Not clear from the words",
};
const fits = (purpose: string, role: string) => !/^(teacher|student)_/.test(purpose) || purpose.startsWith(role);
const PAGE = 25;

interface Shared {
  sessionId: string;
  nameOf: NameOf;
  correct?: Correct;
  participation?: Participation;
}

export function QuestionList({ title, questions, note, ...shared }: Shared & { title: string; questions: Question[]; note?: string }) {
  const [shown, setShown] = useState(PAGE);
  const counts = Object.entries(PURPOSES)
    .map(([key, text]) => [questions.filter((question) => question.purpose === key).length, text] as const)
    .filter(([n]) => n > 0);
  return (
    <ChartCard title={`${title} (${questions.length})`}>
      {counts.length ? (
        <p className="mb-3 text-sm leading-6 text-muted">{counts.map(([n, text]) => `${text}: ${n}`).join(" · ")}. Sorted by their wording, so check them.</p>
      ) : null}
      {questions.length === 0 ? (
        <p className="text-sm text-muted">No questions detected for this role.</p>
      ) : (
        <ul className="space-y-3">
          {questions.slice(0, shown).map((question) => (
            <Row key={question.id} question={question} {...shared} />
          ))}
        </ul>
      )}
      {questions.length > shown ? (
        <button type="button" className={`mt-3 ${smallButton}`} onClick={() => setShown(questions.length)}>
          Show {questions.length - shown} more
        </button>
      ) : null}
      {note ? <p className="mt-3 text-xs text-muted">{note}</p> : null}
    </ChartCard>
  );
}

function outcomeOf(question: Question, participation: Participation | undefined, nameOf: NameOf): { text: string; replied: boolean } | null {
  const reply = participation?.student_responses_to_teacher_questions.find((row) => row.question_id === question.id);
  if (reply) {
    const who = (reply.response_speaker_ids ?? [reply.response_speaker_id]).filter(Boolean).map((id) => nameOf(id)).join(", ");
    const sure = { clear: "", confirmed: ", confirmed by a person", likely: ", likely", weak: ", unsure" }[reply.certainty ?? "clear"];
    return { text: `${participation?.outcome_text?.[reply.outcome ?? ""] ?? "a student replied"}${who ? ` (${who})` : ""}${sure}`, replied: true };
  }
  const silent = participation?.unanswered_teacher_questions.find((row) => row.question_id === question.id);
  if (silent) return { text: `no student reply detected${silent.outcome === "teacher_went_on" ? ", the teacher answered it or moved on" : ""}`, replied: false };
  const again = participation?.questions_followed_by_another?.some((row) => row.question_id === question.id);
  return again ? { text: "the teacher went straight on to another question", replied: false } : null;
}

function Row({ question, sessionId, nameOf, correct, participation }: Shared & { question: Question }) {
  const [open, setOpen] = useState(false);
  const outcome = question.asker_role === "teacher" ? outcomeOf(question, participation, nameOf) : null;
  const send = (item: Record<string, string>) => {
    setOpen(false);
    correct?.([{ question_id: question.id, ...item }]);
  };
  return (
    <li className="rounded-xl bg-canvas px-4 py-3 text-sm">
      <p className="font-medium">{question.text}</p>
      <div className="mt-1 flex items-center gap-2 text-xs text-muted">
        <ClipButton sessionId={sessionId} start={question.start_s - 0.5} end={question.end_s + 8} label={`the question at ${formatClock(question.start_s)}`} />
        <span className="min-w-0 flex-1">
          {formatClock(question.start_s)} · {nameOf(question.asker_speaker_id)}
          {question.purpose ? ` · ${PURPOSES[question.purpose] ?? question.purpose}` : ""}
          {outcome ? ` · ${outcome.text}` : ""}
          {question.review ? ` · ${question.review === "added" ? "added" : "checked"} by a person` : ""}
        </span>
        {correct ? (
          <button type="button" className={`no-print ${smallButton}`} aria-expanded={open} aria-label={`Check the question at ${formatClock(question.start_s)}`} onClick={() => setOpen(!open)}>
            Check
          </button>
        ) : null}
      </div>
      {open && correct ? (
        <div className="no-print mt-3 flex flex-wrap items-center gap-3 text-xs">
          <button type="button" className={smallButton} onClick={() => send({ action: "set_question", verdict: "confirmed" })}>
            It is a question
          </button>
          <button type="button" className={smallButton} onClick={() => send({ action: "set_question", verdict: "rejected" })}>
            Not a question
          </button>
          {outcome ? (
            <button type="button" className={smallButton} onClick={() => send({ action: "set_reply", reply: outcome.replied ? "no_reply" : "replied" })}>
              {outcome.replied ? "Nobody answered it" : "A student did answer"}
            </button>
          ) : null}
          <select
            aria-label={`Purpose of the question at ${formatClock(question.start_s)}`}
            className="rounded-lg border border-line px-2 py-1"
            value={question.purpose ?? ""}
            onChange={(event) => send({ action: "set_question", verdict: "confirmed", purpose: event.target.value })}
          >
            {question.purpose ? null : <option value="">Choose its purpose</option>}
            {Object.entries(PURPOSES)
              .filter(([key]) => fits(key, question.asker_role) || key === question.purpose)
              .map(([key, text]) => (
                <option key={key} value={key}>
                  {text}
                </option>
              ))}
          </select>
        </div>
      ) : null}
    </li>
  );
}

/** Check-ins, quoted questions, and rejected ones: visible on request, never counted. */
export function NotCounted({ questions, ...shared }: Shared & { questions: Question[] }) {
  const [open, setOpen] = useState(false);
  if (!questions.length) return null;
  const n = (type: string) => questions.filter((question) => question.question_type === type).length;
  const parts = [
    n("rhetorical") ? `${n("rhetorical")} check-in${n("rhetorical") === 1 ? "" : "s"} such as "…, right?" ${n("rhetorical") === 1 ? "is" : "are"} not counted.` : "",
    n("reported") ? `${n("reported")} quoted in a story ${n("reported") === 1 ? "is" : "are"} not counted.` : "",
    n("rejected") ? `${n("rejected")} rejected by a person.` : "",
  ].filter(Boolean);
  return (
    <ChartCard title="Questions that expect no answer">
      <p className="text-sm leading-6 text-muted">{parts.join(" ")}</p>
      <button type="button" className={`no-print mt-2 ${smallButton}`} aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? "Hide them" : "Show them"}
      </button>
      {open ? (
        <ul className="mt-3 max-h-96 space-y-3 overflow-auto">
          {questions.map((question) => (
            <Row key={question.id} question={question} {...shared} />
          ))}
        </ul>
      ) : null}
    </ChartCard>
  );
}
