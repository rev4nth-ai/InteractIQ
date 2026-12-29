import type { SameAs, SimilarStudent } from "../learningApi";

/** Ask about names that are nearly the same as a known student. */
export function SameStudent({ rows, answers, onAnswer }: { rows: SimilarStudent[]; answers: SameAs; onAnswer: (next: SameAs) => void }) {
  if (rows.length === 0) return null;
  return (
    <fieldset className="space-y-3 rounded-2xl bg-amber-50 p-4 text-sm leading-6 text-amber-950">
      <legend className="sr-only">Similar names</legend>
      <p className="font-medium">Is this the same student?</p>
      {rows.map((row) => (
        <label key={row.display_name} className="flex flex-wrap items-center gap-2">
          <span>
            Row {row.row}: <strong>{row.display_name}</strong>
          </span>
          <select
            aria-label={`Who is ${row.display_name}?`}
            className="rounded-xl border border-line bg-white px-3 py-1.5"
            value={row.display_name in answers ? (answers[row.display_name] ?? "new") : ""}
            onChange={(event) => onAnswer({ ...answers, [row.display_name]: event.target.value === "new" ? null : event.target.value })}
          >
            <option value="" disabled>
              Choose…
            </option>
            <option value={row.similar_to.student_id}>Same as {row.similar_to.display_name}</option>
            <option value="new">A different, new student</option>
          </select>
        </label>
      ))}
    </fieldset>
  );
}

export const allAnswered = (rows: SimilarStudent[], answers: SameAs) => rows.every((row) => row.display_name in answers);
