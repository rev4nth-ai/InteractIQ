import { formatClock, formatPct, formatSeconds } from "../lib/format";
import { ChartCard, type NameOf, type Participation } from "./parts";

export function ParticipationPanel({ participation, nameOf, duration }: { participation: Participation; nameOf: NameOf; duration: number }) {
  const { activity, exchanges, question_outcomes: outcomes, pattern_text: patterns } = participation;
  const voices = participation.speakers;
  return (
    <ChartCard title="Participation">
      <p className="mb-4 text-sm leading-6 text-muted">{participation.disclaimer}</p>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[46rem] text-left text-sm">
          <thead className="text-muted">
            <tr>
              {["Voice", "Talk time", "Of the class", "Turns", "Average", "Longest", "Questions", "Replies", "How they took part"].map((name) => (
                <th key={name} scope="col" className="pb-2 pr-4 font-medium">
                  {name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {voices.map((row) => (
              <tr key={row.speaker_id} className="border-t border-line align-top">
                <th scope="row" className="py-2 pr-4 font-medium">{nameOf(row.speaker_id)}</th>
                <td className="py-2 pr-4 tabular-nums">{formatSeconds(row.talk_s)}</td>
                <td className="py-2 pr-4 tabular-nums">{row.talk_pct_of_recording == null ? "—" : formatPct(row.talk_pct_of_recording)}</td>
                <td className="py-2 pr-4 tabular-nums">{row.turn_count}</td>
                <td className="py-2 pr-4 tabular-nums">{formatSeconds(row.average_turn_s)}</td>
                <td className="py-2 pr-4 tabular-nums">{row.longest_turn_s == null ? "—" : formatSeconds(row.longest_turn_s)}</td>
                <td className="py-2 pr-4 tabular-nums">{row.questions_asked ?? "—"}</td>
                <td className="py-2 pr-4 tabular-nums">{row.role === "student" ? (row.replies_to_teacher ?? "—") : ""}</td>
                <td className="py-2 text-muted">{(row.patterns ?? []).map((key) => patterns?.[key] ?? key).join(", ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {activity && activity.part_s > 0 ? (
        <div className="mt-6">
          <h3 className="mb-3 font-medium">Who spoke when</h3>
          <div className="space-y-1.5">
            {voices.map((row) => {
              const parts = activity.voices[row.speaker_id] ?? [];
              return (
                <div key={row.speaker_id} className="flex items-center gap-3 text-xs">
                  <span className="w-28 shrink-0 truncate">{nameOf(row.speaker_id)}</span>
                  <span className="flex h-4 flex-1 gap-px" role="img" aria-label={`${nameOf(row.speaker_id)} spoke in ${parts.filter((v) => v > 0).length} of ${parts.length} parts of the class`}>
                    {parts.map((value, index) => (
                      <span
                        key={index}
                        className="flex-1 rounded-[2px]"
                        title={`${formatClock(index * activity.part_s)}: ${formatSeconds(value)}`}
                        style={{ backgroundColor: value <= 0 ? "#eef1f5" : row.role === "teacher" ? "#e73072" : "#1f7a5c", opacity: value <= 0 ? 1 : 0.25 + 0.75 * Math.min(1, value / activity.part_s) }}
                      />
                    ))}
                  </span>
                </div>
              );
            })}
          </div>
          <p className="mt-2 flex justify-between pl-32 text-xs text-muted">
            <span>0:00</span>
            <span>{formatClock(duration)}</span>
          </p>
        </div>
      ) : null}

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        {exchanges ? (
          <div>
            <h3 className="mb-2 font-medium">Who spoke after whom</h3>
            <ul className="space-y-1 text-sm">
              <li>Teacher, then a student: {exchanges.teacher_to_student}</li>
              <li>A student, then the teacher: {exchanges.student_to_teacher}</li>
              <li>A student, then another student: {exchanges.student_to_student}</li>
            </ul>
            {exchanges.pairs.length ? (
              <p className="mt-2 text-xs leading-5 text-muted">
                Most often: {exchanges.pairs.slice(0, 5).map((pair) => `${nameOf(pair.from)} → ${nameOf(pair.to)} (${pair.count})`).join(", ")}. The order of speakers does not show who was meant.
              </p>
            ) : null}
          </div>
        ) : null}
        {outcomes && participation.teacher_questions ? (
          <div>
            <h3 className="mb-2 font-medium">What followed the {participation.teacher_questions} teacher questions</h3>
            <ul className="space-y-1 text-sm">
              {Object.entries(outcomes)
                .filter(([, n]) => n > 0)
                .map(([key, n]) => (
                  <li key={key}>
                    {(participation.outcome_text?.[key] ?? key).replace(/^./, (c) => c.toUpperCase())}: {n}
                  </li>
                ))}
            </ul>
            <p className="mt-2 text-xs leading-5 text-muted">A reply counts when it starts within {participation.reply_window_s ?? 8} seconds. Quiet and one-word replies can be missed.</p>
          </div>
        ) : null}
      </div>
    </ChartCard>
  );
}
