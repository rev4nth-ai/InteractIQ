import { useState } from "react";
import * as learning from "../learningApi";
import { buttonClass, ErrorNote, inputClass, quietButton, today } from "./ui";

const EMPTY: learning.QuizDraftItem = { topic: "", prompt: "", options: ["", "", "", ""], correct_index: -1 };
const letter = (index: number) => String.fromCharCode(65 + index);

/** Write or check a multiple-choice quiz before it is saved with its answer key. */
export function QuizEditor({
  classroomId,
  start,
  onSaved,
  onCancel,
}: {
  classroomId: string;
  start?: learning.QuizDraftItem[];
  onSaved: (assessmentId: string) => void;
  onCancel: () => void;
}) {
  const [title, setTitle] = useState("");
  const [heldOn, setHeldOn] = useState(today);
  const [items, setItems] = useState<learning.QuizDraftItem[]>(start?.length ? start : [EMPTY]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const change = (index: number, part: Partial<learning.QuizDraftItem>) =>
    setItems((rows) => rows.map((row, at) => (at === index ? { ...row, ...part } : row)));

  const save = async () => {
    setError(null);
    const ready = items.map((item) => {
      // Empty options are left out, so the number of the right answer has to move with them.
      const kept = item.options.map((text, at) => ({ text: text.trim(), at })).filter((option) => option.text);
      return { topic: item.topic.trim(), prompt: item.prompt.trim(), options: kept.map((o) => o.text), correct_index: kept.findIndex((o) => o.at === item.correct_index) };
    });
    const wrong = ready.findIndex((item) => !item.topic || !item.prompt || item.options.length < 2 || item.correct_index < 0);
    if (!title.trim() || wrong >= 0) {
      setError(title.trim() ? `Question ${wrong + 1} needs a topic, a text, two options, and a marked right answer.` : "Give the quiz a title.");
      return;
    }
    setBusy(true);
    try {
      const saved = await learning.addQuiz(classroomId, { title: title.trim(), held_on: heldOn, items: ready });
      onSaved(saved.assessment_id);
    } catch (err) {
      setError(learning.errorText(err, "Could not save the quiz."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="grid gap-3 md:grid-cols-[1fr_12rem]">
        <label className="text-sm font-medium">
          Quiz title
          <input value={title} maxLength={160} onChange={(e) => setTitle(e.target.value)} className={`mt-1 ${inputClass}`} />
        </label>
        <label className="text-sm font-medium">
          Date
          <input type="date" value={heldOn} onChange={(e) => setHeldOn(e.target.value)} className={`mt-1 ${inputClass}`} />
        </label>
      </div>
      {items.map((item, index) => (
        <fieldset key={index} className="space-y-3 rounded-2xl border border-line p-4">
          <legend className="px-2 text-sm font-semibold">Question {index + 1}</legend>
          <div className="grid gap-3 md:grid-cols-[1fr_12rem]">
            <input aria-label={`Question ${index + 1} text`} placeholder="Question" maxLength={1000} value={item.prompt} onChange={(e) => change(index, { prompt: e.target.value })} className={inputClass} />
            <input aria-label={`Question ${index + 1} topic`} placeholder="Topic" maxLength={120} value={item.topic} onChange={(e) => change(index, { topic: e.target.value })} className={inputClass} />
          </div>
          <p className="text-xs text-muted">
            Mark the right answer with the button in front of it.
            {item.suggested_index == null ? "" : ` The AI suggests ${letter(item.suggested_index)}, which can be wrong.`}
          </p>
          {item.options.map((option, at) => (
            <div key={at} className="flex items-center gap-3">
              <input
                type="radio"
                name={`right-${index}`}
                aria-label={`${letter(at)} is right in question ${index + 1}`}
                checked={item.correct_index === at}
                onChange={() => change(index, { correct_index: at })}
              />
              <span className="w-4 text-sm text-muted">{letter(at)}</span>
              <input
                aria-label={`Option ${letter(at)} of question ${index + 1}`}
                maxLength={300}
                value={option}
                onChange={(e) => change(index, { options: item.options.map((text, i) => (i === at ? e.target.value : text)) })}
                className={inputClass}
              />
            </div>
          ))}
          {items.length > 1 ? (
            <button type="button" className="text-xs font-medium text-muted underline" onClick={() => setItems((rows) => rows.filter((_, at) => at !== index))}>
              Remove question {index + 1}
            </button>
          ) : null}
        </fieldset>
      ))}
      <ErrorNote message={error} />
      <div className="flex flex-wrap gap-3">
        <button type="button" className={buttonClass} disabled={busy} onClick={() => void save()}>
          {busy ? "Saving…" : "Save quiz"}
        </button>
        <button type="button" className={quietButton} disabled={items.length >= 50} onClick={() => setItems((rows) => [...rows, { ...EMPTY, topic: rows[rows.length - 1]?.topic ?? "" }])}>
          Add a question
        </button>
        <button type="button" className={quietButton} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </div>
  );
}
