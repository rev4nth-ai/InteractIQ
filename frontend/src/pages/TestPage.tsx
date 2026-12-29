import { FormEvent, useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { allAnswered, SameStudent } from "../components/SameStudent";
import { buttonClass, count, day, Empty, ErrorNote, inputClass, Panel, pct, quietButton, Table } from "../components/ui";
import * as learning from "../learningApi";
import { readCsv } from "../lib/csvFile";

const letter = (index: number) => String.fromCharCode(65 + index);

/** One test: its questions, every mark, what students chose, and who changed what. */
export function TestPage() {
  const { assessmentId = "" } = useParams();
  const [test, setTest] = useState<learning.TestDetail | null>(null);
  const [canEdit, setCanEdit] = useState(false);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [reason, setReason] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    learning
      .getTest(assessmentId)
      .then((detail) => {
        setTest(detail);
        return learning.getClassroom(detail.classroom_id).then((room) => setCanEdit(room.can_edit));
      })
      .catch((err: unknown) => setError(learning.errorText(err, "Could not load this test.")));
  }, [assessmentId]);
  useEffect(load, [load]);

  if (!test) return error ? <ErrorNote message={error} /> : <Empty>Loading the test…</Empty>;

  const isQuiz = test.items.length > 0 && test.items.every((item) => item.options);
  const key = (student: string, item: string) => `${student}|${item}`;
  const saved = (student: learning.TestDetail["students"][number], item: string) => student.marks[item]?.marks;
  const changes = test.students.flatMap((student) =>
    test.items.flatMap((item) => {
      const typed = draft[key(student.student_id, item.item_id)];
      if (typed === undefined) return [];
      const marks = typed.trim() === "" ? null : Number(typed.replace(",", "."));
      return marks === (saved(student, item.item_id) ?? null) ? [] : [{ student_id: student.student_id, item_id: item.item_id, marks }];
    }),
  );
  const invalid = changes.some((row) => row.marks !== null && !(row.marks >= 0 && row.marks <= (test.items.find((i) => i.item_id === row.item_id)?.max_marks ?? 0)));
  const overwrites = changes.some((row) => test.students.find((s) => s.student_id === row.student_id)?.marks[row.item_id]);

  const save = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    try {
      const done = await learning.changeMarks(test.assessment_id, changes, reason);
      setNotice(`${count(done.marks_added, "mark")} added, ${count(done.marks_changed, "mark")} changed.`);
      setDraft({});
      setReason("");
      load();
    } catch (err) {
      setError(learning.errorText(err, "Could not save the marks."));
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <Link to={`/classrooms/${test.classroom_id}`} className="text-sm font-medium text-accent">
          Back to the classroom
        </Link>
        <h1 className="mt-1 text-3xl font-semibold">{test.title}</h1>
        <p className="mt-1 text-sm text-muted">
          {test.kind} · {day(test.held_on)} · {count(test.items.length, isQuiz ? "question" : "topic")}
        </p>
      </div>
      <ErrorNote message={error} />

      <Panel title="How each question went">
        <ul className="space-y-3 text-sm leading-6">
          {test.items.map((item, index) => {
            const row = test.analysis[index];
            return (
              <li key={item.item_id} className="rounded-2xl bg-canvas p-4">
                <p className="font-medium">
                  {index + 1}. {item.prompt || item.topic}
                  {item.prompt ? <span className="font-normal text-muted"> · {item.topic}</span> : null}
                </p>
                <p className="text-muted">
                  {row.answered ? `Average ${pct(row.average_pct)} from ${count(row.answered, "student")}` : "No marks yet"}
                </p>
                {item.options ? (
                  <ul className="mt-2">
                    {item.options.map((option, at) => (
                      <li key={option} className={at === item.correct_index ? "font-medium text-emerald-800" : ""}>
                        {letter(at)}. {option}
                        {at === item.correct_index ? " (right)" : ""}
                        {row.choices ? <span className="font-normal text-muted"> · chosen by {row.choices[at]}</span> : null}
                      </li>
                    ))}
                  </ul>
                ) : null}
                {row.common_wrong ? (
                  <p className="mt-2 rounded-xl bg-amber-50 px-3 py-2 text-amber-950">
                    {row.common_wrong.count} of {row.common_wrong.of} students chose "{row.common_wrong.text}". This may be a shared misunderstanding. Ask them how they got there.
                  </p>
                ) : null}
              </li>
            );
          })}
        </ul>
      </Panel>

      {isQuiz && canEdit ? <Answers test={test} onSaved={load} /> : null}

      <Panel title="Marks">
        {test.students.length === 0 ? <Empty>No students in this class yet.</Empty> : null}
        {test.students.length ? (
          <form onSubmit={(event) => void save(event)} className="space-y-4">
            <Table head={["Student", ...test.items.map((item, index) => `${isQuiz ? `${index + 1}.` : item.topic} /${item.max_marks}`)]}>
              {test.students.map((student) => (
                <tr key={student.student_id} className="border-t border-line">
                  <td className="py-2 pr-4 font-medium">{student.display_name}</td>
                  {test.items.map((item, index) => {
                    const id = key(student.student_id, item.item_id);
                    const value = saved(student, item.item_id);
                    const answer = student.marks[item.item_id]?.answer;
                    return (
                      <td key={item.item_id} className="pr-4">
                        {canEdit ? (
                          <input
                            inputMode="decimal"
                            aria-label={`${student.display_name}, ${isQuiz ? `question ${index + 1}` : item.topic}`}
                            className={`w-20 rounded-xl border px-2 py-1 ${id in draft ? "border-accent" : "border-line"}`}
                            value={draft[id] ?? (value === undefined ? "" : String(value))}
                            onChange={(event) => setDraft((all) => ({ ...all, [id]: event.target.value }))}
                          />
                        ) : (
                          (value ?? "—")
                        )}
                        {item.options && answer != null ? <span className="ml-1 text-xs text-muted">{letter(Number(answer))}</span> : null}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </Table>
            {canEdit && changes.length ? (
              <div className="space-y-3 rounded-2xl bg-canvas p-4 text-sm">
                <p>
                  {count(changes.length, "mark")} edited. {invalid ? "Some are not between 0 and the maximum." : ""}
                </p>
                {overwrites ? (
                  <label className="block font-medium">
                    Why are they changed? The old marks and this reason are kept.
                    <input required minLength={3} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} className={`mt-1 ${inputClass}`} />
                  </label>
                ) : null}
                <div className="flex gap-3">
                  <button type="submit" className={buttonClass} disabled={invalid}>
                    Save changes
                  </button>
                  <button type="button" className={quietButton} onClick={() => setDraft({})}>
                    Undo
                  </button>
                </div>
              </div>
            ) : null}
            {notice ? <p role="status" className="text-sm text-emerald-800">{notice}</p> : null}
          </form>
        ) : null}
        <p className="mt-4 text-xs leading-5 text-muted">An empty field means not assessed. It is never counted as zero.</p>
      </Panel>

      {test.history.length ? (
        <Panel title="Changed marks">
          <Table head={["When", "Student", "Question or topic", "Before", "After", "Reason", "By"]}>
            {test.history.map((row) => {
              const index = test.items.findIndex((item) => item.item_id === row.item_id);
              return (
                <tr key={row.id} className="border-t border-line">
                  <td className="py-2 pr-4 whitespace-nowrap">{new Date(row.changed_at).toLocaleString()}</td>
                  <td className="pr-4">{row.display_name ?? "Removed student"}</td>
                  <td className="pr-4">{isQuiz ? `Question ${index + 1}` : test.items[index]?.topic}</td>
                  <td className="pr-4">{row.old_marks ?? "—"}</td>
                  <td className="pr-4">{row.new_marks ?? "removed"}</td>
                  <td className="pr-4">{row.reason}</td>
                  <td>{row.changed_by_email ?? "—"}</td>
                </tr>
              );
            })}
          </Table>
        </Panel>
      ) : null}
    </div>
  );
}

function Answers({ test, onSaved }: { test: learning.TestDetail; onSaved: () => void }) {
  const [text, setText] = useState("");
  const [similar, setSimilar] = useState<learning.SimilarStudent[]>([]);
  const [same, setSame] = useState<learning.SameAs>({});
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const head = ["Student", ...test.items.map((_, index) => `Q${index + 1}`)].join(",");

  const save = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    try {
      const done = await learning.addAnswers(test.assessment_id, text, same);
      setSimilar(done.similar);
      if (!done.saved) return;
      setNotice(`${count(done.marks_added, "answer")} marked, ${count(done.marks_changed, "mark")} changed.`);
      setText("");
      onSaved();
    } catch (err) {
      setError(learning.errorText(err, "Could not read the answers."));
    }
  };

  return (
    <Panel title="Enter answers">
      <form className="space-y-4" onSubmit={(event) => void save(event)}>
        <label className="block text-sm font-medium">
          One row for each student, with the letters they chose. They are marked from the answer key.
          <textarea required rows={5} value={text} onChange={(e) => setText(e.target.value)} placeholder={`${head}\nAsha Kumar,${test.items.map(() => "A").join(",")}`} className={`mt-1 font-mono ${inputClass}`} />
        </label>
        <SameStudent rows={similar} answers={same} onAnswer={setSame} />
        <ErrorNote message={error} />
        {notice ? <p role="status" className="text-sm text-emerald-800">{notice}</p> : null}
        <div className="flex flex-wrap gap-3">
          <button type="submit" className={buttonClass} disabled={!allAnswered(similar, same)}>
            Mark the answers
          </button>
          <button
            type="button"
            className={quietButton}
            onClick={() => setText([head, ...test.students.map((student) => `${student.display_name}${",".repeat(test.items.length)}`)].join("\n"))}
          >
            Fill in the class list
          </button>
          <label className={`${quietButton} cursor-pointer`}>
            Choose a CSV file
            <input
              type="file"
              accept=".csv,.tsv,.txt,text/csv"
              className="sr-only"
              onChange={(event) => {
                const file = event.target.files?.[0];
                event.target.value = "";
                if (file) void readCsv(file).then(setText);
              }}
            />
          </label>
        </div>
      </form>
    </Panel>
  );
}
