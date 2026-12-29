import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, createClassroom, listClassrooms, type Classroom } from "../api";

export function ClassroomsPage() {
  const [rows, setRows] = useState<Classroom[]>([]);
  const [name, setName] = useState("");
  const [subject, setSubject] = useState("");
  const [teacherName, setTeacherName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const refresh = () => {
    listClassrooms()
      .then(setRows)
      .catch((err: unknown) => setError(err instanceof ApiError ? err.message : "Could not load classrooms."));
  };

  useEffect(() => {
    refresh();
  }, []);

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await createClassroom({ name, subject, teacher_name: teacherName });
      setName("");
      setSubject("");
      setTeacherName("");
      refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create the classroom.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid gap-6 lg:grid-cols-[0.9fr_1.1fr]">
      <form className="rounded-[28px] border border-line bg-white p-6" onSubmit={(event) => void onSubmit(event)}>
        <h1 className="text-3xl font-semibold">Classrooms</h1>
        <p className="mt-2 text-sm leading-6 text-muted">
          Create a classroom before recording. Sessions stay isolated by classroom and session ID.
        </p>
        <label className="mt-6 block">
          <span className="mb-2 block text-sm font-medium">Classroom name</span>
          <input value={name} onChange={(event) => setName(event.target.value)} className="w-full rounded-2xl border border-line px-4 py-3" />
        </label>
        <label className="mt-4 block">
          <span className="mb-2 block text-sm font-medium">Subject</span>
          <input value={subject} onChange={(event) => setSubject(event.target.value)} className="w-full rounded-2xl border border-line px-4 py-3" />
        </label>
        <label className="mt-4 block">
          <span className="mb-2 block text-sm font-medium">Teacher name</span>
          <input value={teacherName} onChange={(event) => setTeacherName(event.target.value)} className="w-full rounded-2xl border border-line px-4 py-3" />
        </label>
        {error ? <p className="mt-4 rounded-2xl bg-red-50 px-4 py-3 text-sm text-danger">{error}</p> : null}
        <button type="submit" disabled={busy} className="mt-5 rounded-full bg-accent px-5 py-3 text-sm font-semibold text-white disabled:opacity-60">
          {busy ? "Saving…" : "Create classroom"}
        </button>
      </form>
      <section className="rounded-[28px] border border-line bg-white p-6">
        <h2 className="text-xl font-semibold">Existing classrooms</h2>
        {rows.length === 0 ? <p className="mt-4 text-sm text-muted">No classrooms yet.</p> : null}
        <ul className="mt-4 divide-y divide-line">
          {rows.map((row) => (
            <li key={row.classroom_id} className="py-3">
              <Link to={`/classrooms/${row.classroom_id}`} className="font-medium text-accent">
                {row.name}
              </Link>
              <p className="text-sm text-muted">
                {row.subject || "No subject"} · {row.teacher_name || "Teacher not named"}
              </p>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
