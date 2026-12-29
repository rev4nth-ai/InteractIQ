import { FormEvent, useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { downloadFile } from "../api";
import * as learning from "../learningApi";
import { readCsv } from "../lib/csvFile";
import { QuizEditor } from "./QuizEditor";
import { allAnswered, SameStudent } from "./SameStudent";
import { buttonClass, change, count, day, Empty, ErrorNote, inputClass, Panel, pct, quietButton, Remove, Table, today } from "./ui";

const SAMPLE = "Student,Ref,Fractions/10,Decimals/5\nStudent A,1,8,4\nStudent B,2,5,";

export function MarksTab({ id, canEdit }: { id: string; canEdit: boolean }) {
  const navigate = useNavigate();
  const [students, setStudents] = useState<learning.StudentRow[] | null>(null);
  const [tests, setTests] = useState<learning.Assessment[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [adding, setAdding] = useState<"marks" | "quiz" | "students" | null>(null);

  const refresh = useCallback(() => {
    Promise.all([learning.getStudents(id), learning.getAssessments(id)])
      .then(([rows, saved]) => {
        setStudents(rows);
        setTests(saved);
      })
      .catch((err: unknown) => setError(learning.errorText(err, "Could not load students and marks.")));
  }, [id]);
  useEffect(refresh, [refresh]);

  const act = (work: Promise<unknown>) => {
    setError(null);
    work.then(refresh).catch((err: unknown) => setError(learning.errorText(err, "That did not work. Try again.")));
  };

  const edit = (row: learning.StudentRow) => {
    const name = window.prompt("Student name", row.display_name)?.trim();
    if (!name) return;
    const ref = window.prompt("Ref or roll number (may be empty)", row.external_ref ?? "");
    if (ref === null) return;
    const twin = students?.find((other) => other.student_id !== row.student_id && other.display_name.toLowerCase() === name.toLowerCase());
    if (twin && window.confirm(`${twin.display_name} is already in this class. Join the two entries into one student?`)) {
      act(learning.mergeStudent(row.student_id, twin.student_id));
      return;
    }
    act(learning.editStudent(row.student_id, name, ref.trim() || null));
  };

  return (
    <div className="space-y-6">
      <ErrorNote message={error} />
      {canEdit ? (
        <div className="flex flex-wrap gap-3">
          <button type="button" className={buttonClass} onClick={() => setAdding("marks")}>
            Add marks
          </button>
          <button type="button" className={quietButton} onClick={() => setAdding("quiz")}>
            New quiz
          </button>
          <button type="button" className={quietButton} onClick={() => setAdding("students")}>
            Add a class list
          </button>
        </div>
      ) : null}
      {adding === "marks" ? <AddMarks id={id} onSaved={refresh} onClose={() => setAdding(null)} /> : null}
      {adding === "students" ? <AddStudents id={id} onSaved={refresh} onClose={() => setAdding(null)} /> : null}
      {adding === "quiz" ? (
        <Panel title="New quiz">
          <QuizEditor classroomId={id} onSaved={(test) => navigate(`/tests/${test}`)} onCancel={() => setAdding(null)} />
        </Panel>
      ) : null}

      <Panel
        title="Students"
        aside={
          students?.length ? (
            <button type="button" className={quietButton} onClick={() => act(downloadFile(`/api/classrooms/${id}/progress.csv`, "progress.csv"))}>
              Export progress
            </button>
          ) : null
        }
      >
        {!students && !error ? <Empty>Loading students…</Empty> : null}
        {students?.length === 0 ? <Empty>No students yet. Add a class list, or add marks and the students are created.</Empty> : null}
        {students?.length ? (
          <Table head={["Student", "Overall", "Change", "Tests", "Needs support in", ""]}>
            {students.map((row) => (
              <tr key={row.student_id} className="border-t border-line">
                <td className="py-3 pr-4">
                  <Link to={`/students/${row.student_id}`} className="font-medium text-accent">
                    {row.display_name}
                  </Link>
                  {row.external_ref ? <span className="text-muted"> · {row.external_ref}</span> : null}
                </td>
                <td className="pr-4">{pct(row.overall_pct)}</td>
                <td className="pr-4">{change(row.change_pct)}</td>
                <td className="pr-4">{row.assessments}</td>
                <td className="pr-4">{row.needs_support.join(", ") || "—"}</td>
                <td className="whitespace-nowrap">
                  {canEdit ? (
                    <>
                      <button type="button" className="mr-3 text-xs font-medium text-muted underline" aria-label={`Edit ${row.display_name}`} onClick={() => edit(row)}>
                        Edit
                      </button>
                      <Remove label={`Remove ${row.display_name}`} confirm={`Remove ${row.display_name} and all their marks?`} onConfirm={() => act(learning.deleteStudent(row.student_id))} />
                    </>
                  ) : null}
                </td>
              </tr>
            ))}
          </Table>
        ) : null}
      </Panel>

      <Panel title="Tests and quizzes">
        {tests?.length === 0 ? <Empty>No tests yet.</Empty> : null}
        <ul className="divide-y divide-line text-sm">
          {tests?.map((row) => (
            <li key={row.assessment_id} className="flex flex-wrap items-center justify-between gap-3 py-3">
              <span>
                <Link to={`/tests/${row.assessment_id}`} className="font-medium text-accent">
                  {row.title}
                </Link>
                <span className="text-muted">
                  {" "}
                  · {row.kind} · {day(row.held_on)} · {count(row.students_marked, "student")} · {[...new Set(row.items.map((i) => i.topic))].join(", ")}
                </span>
              </span>
              {canEdit ? (
                <Remove label={`Delete ${row.title}`} confirm={`Delete "${row.title}" and its marks?`} onConfirm={() => act(learning.deleteAssessment(row.assessment_id))} />
              ) : null}
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}

function AddStudents({ id, onSaved, onClose }: { id: string; onSaved: () => void; onClose: () => void }) {
  const [text, setText] = useState("");
  const [similar, setSimilar] = useState<learning.SimilarStudent[]>([]);
  const [answers, setAnswers] = useState<learning.SameAs>({});
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const save = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    try {
      const done = await learning.importStudents(id, text, answers);
      setSimilar(done.similar);
      if (!done.saved) return;
      setNotice(`${count(done.added, "student")} added, ${done.already_there} already in the class.`);
      setText("");
      onSaved();
    } catch (err) {
      setError(learning.errorText(err, "Could not add the class list."));
    }
  };

  return (
    <Panel title="Add a class list">
      <form className="space-y-4" onSubmit={(event) => void save(event)}>
        <label className="block text-sm font-medium">
          One student on each line. You can add a roll number after a comma.
          <textarea required rows={6} value={text} onChange={(e) => setText(e.target.value)} placeholder={"Asha Kumar, 1\nBen Lee, 2"} className={`mt-1 font-mono ${inputClass}`} />
        </label>
        <SameStudent rows={similar} answers={answers} onAnswer={setAnswers} />
        <ErrorNote message={error} />
        {notice ? <p role="status" className="text-sm text-emerald-800">{notice}</p> : null}
        <div className="flex gap-3">
          <button type="submit" className={buttonClass} disabled={!allAnswered(similar, answers)}>
            Add students
          </button>
          <button type="button" className={quietButton} onClick={onClose}>
            Close
          </button>
        </div>
      </form>
    </Panel>
  );
}

function AddMarks({ id, onSaved, onClose }: { id: string; onSaved: () => void; onClose: () => void }) {
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState("quiz");
  const [heldOn, setHeldOn] = useState(today);
  const [csv, setCsv] = useState("");
  const [check, setCheck] = useState<learning.MarksCheck | null>(null);
  const [answers, setAnswers] = useState<learning.SameAs>({});
  const [replace, setReplace] = useState(false);
  const [reason, setReason] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const body = { title, kind, held_on: heldOn, csv_text: csv, same_as: answers };

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (err) {
      setError(learning.errorText(err, "That did not work. Nothing was saved."));
    } finally {
      setBusy(false);
    }
  };
  const save = () =>
    run(async () => {
      const saved = await learning.addMarksheet(id, { ...body, on_duplicate: replace ? "replace" : "refuse", reason });
      setNotice(
        `Saved ${count(saved.marks_saved, "mark")}.${saved.marks_changed ? ` ${count(saved.marks_changed, "mark")} changed; the old values are kept in the history.` : ""} ${count(saved.students_added, "new student")}.`,
      );
      setCheck(null);
      setCsv("");
      setTitle("");
      setAnswers({});
      setReplace(false);
      onSaved();
    });
  // Any edit after a check makes the check out of date.
  const edited = <T,>(set: (value: T) => void) => (value: T) => {
    set(value);
    setCheck(null);
    setNotice(null);
  };
  const same = check?.duplicate;
  const ready = check && check.errors.length === 0 && allAnswered(check.similar, answers) && (!same || replace);

  return (
    <Panel title="Add marks">
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault();
          void run(async () => setCheck(await learning.checkMarks(id, body)));
        }}
      >
        <div className="grid gap-3 md:grid-cols-3">
          <label className="text-sm font-medium">
            Title
            <input required value={title} maxLength={160} onChange={(e) => edited(setTitle)(e.target.value)} className={`mt-1 ${inputClass}`} />
          </label>
          <label className="text-sm font-medium">
            Type
            <select value={kind} onChange={(e) => setKind(e.target.value)} className={`mt-1 ${inputClass}`}>
              <option value="quiz">Quiz</option>
              <option value="exam">Exam</option>
              <option value="marksheet">Marksheet</option>
            </select>
          </label>
          <label className="text-sm font-medium">
            Date
            <input required type="date" max={today()} value={heldOn} onChange={(e) => edited(setHeldOn)(e.target.value)} className={`mt-1 ${inputClass}`} />
          </label>
        </div>
        <label className="block text-sm font-medium">
          Paste from a spreadsheet, or choose a CSV file
          <textarea required rows={6} value={csv} onChange={(e) => edited(setCsv)(e.target.value)} placeholder={SAMPLE} className={`mt-1 font-mono ${inputClass}`} />
        </label>
        <p className="text-sm leading-6 text-muted">
          Name each column with its topic and maximum marks, for example "Fractions/10" or "Fractions (10)". Leave a cell blank or write "absent" if a
          student missed it. Blanks are never counted as zero.
        </p>
        <div className="flex flex-wrap items-center gap-3">
          <button type="submit" disabled={busy} className={buttonClass}>
            {busy ? "Working…" : "Check"}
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
                if (file) void readCsv(file).then(edited(setCsv));
              }}
            />
          </label>
          <button type="button" className={quietButton} onClick={onClose}>
            Close
          </button>
        </div>
        <ErrorNote message={error} />
        {notice ? <p role="status" className="text-sm text-emerald-800">{notice}</p> : null}
        {check ? (
          <section aria-label="Result of the check" className="space-y-4 rounded-2xl border border-line p-4 text-sm leading-6">
            {check.errors.length ? (
              <div role="alert" className="text-danger">
                <p className="font-medium">Correct {count(check.errors.length, "problem")} first. Nothing was saved.</p>
                <ul className="list-disc pl-5">{check.errors.map((text) => <li key={text}>{text}</li>)}</ul>
              </div>
            ) : (
              <p>
                {count(check.marks, "mark")} for {count(check.students, "student")} in {check.items.map((i) => `${i.topic} (${i.max_marks})`).join(", ")}.
                {check.new_students.length ? ` New in this class: ${check.new_students.join(", ")}.` : " All students are already in the class."}
              </p>
            )}
            {check.warnings.length ? <ul className="list-disc pl-5 text-muted">{check.warnings.map((text) => <li key={text}>{text}</li>)}</ul> : null}
            <SameStudent rows={check.similar} answers={answers} onAnswer={setAnswers} />
            {same ? (
              <div className="space-y-2 rounded-2xl bg-amber-50 p-4 text-amber-950">
                <p className="font-medium">
                  "{same.title}" on {day(same.held_on)} is already saved.
                </p>
                {same.can_replace ? (
                  <>
                    {same.changes.length ? (
                      <ul className="list-disc pl-5">
                        {same.changes.slice(0, 20).map((row) => (
                          <li key={`${row.student}-${row.topic}-${row.old_marks}`}>
                            {row.student}, {row.topic}: {row.old_marks} becomes {row.new_marks}
                          </li>
                        ))}
                        {same.changes.length > 20 ? <li>and {same.changes.length - 20} more</li> : null}
                      </ul>
                    ) : (
                      <p>No existing mark would change. New marks would be added.</p>
                    )}
                    <label className="flex items-center gap-2">
                      <input type="checkbox" checked={replace} onChange={(e) => setReplace(e.target.checked)} />
                      Update the saved test
                    </label>
                    {replace && same.changes.length ? (
                      <input aria-label="Reason for the change" placeholder="Reason, for example: papers marked again" maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} className={inputClass} />
                    ) : null}
                  </>
                ) : (
                  <p>Its columns are different. Give this test another title.</p>
                )}
              </div>
            ) : null}
            <button type="button" className={buttonClass} disabled={!ready || busy} onClick={() => void save()}>
              Save marks
            </button>
          </section>
        ) : null}
      </form>
    </Panel>
  );
}
