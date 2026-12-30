import { formatPct, formatSeconds } from "../lib/format";
import type { AnalyticsResult } from "../types";
import { ChartCard } from "./parts";

const PARTS = [
  ["teacher", "Teacher", "#e73072", "A turn given to the teacher's voice"],
  ["student", "Students", "#1f7a5c", "A turn given to a student's voice"],
  ["other_voice", "Other voices", "#7a5cc9", "Not part of the class, for example a licence announcement"],
  ["overlap", "Two voices at once", "#b45f06", "Two voices that could not be told apart. It is not added to either side"],
  ["unnamed", "Unclear voice", "#c9842a", "Speech that could not be given to anybody"],
  ["silence", "Silence", "#d5dbe1", "No speech was detected"],
] as const;

/** Every second of the class is in exactly one row, so the rows add up to the recording. */
export function TimeAccount({ account }: { account: NonNullable<AnalyticsResult["accounting"]> }) {
  const rows = PARTS.filter(([key]) => (account.parts_s[key] ?? 0) > 0.05);
  return (
    <ChartCard title="Where the time went">
      <div className="flex h-6 overflow-hidden rounded-lg border border-line" role="img" aria-label={rows.map(([key, name]) => `${name} ${formatPct(account.parts_pct[key])}`).join(", ")}>
        {rows.map(([key, , color]) => (
          <span key={key} style={{ width: `${account.parts_pct[key]}%`, backgroundColor: color }} />
        ))}
      </div>
      <table className="mt-4 w-full text-left text-sm">
        <tbody>
          {rows.map(([key, name, color, meaning]) => (
            <tr key={key} className="border-b border-line last:border-0">
              <th scope="row" className="py-2 pr-3 font-medium">
                <span className="mr-2 inline-block h-2.5 w-2.5 rounded-sm" style={{ backgroundColor: color }} />
                {name}
                <span className="block text-xs font-normal text-muted">{meaning}</span>
              </th>
              <td className="py-2 pr-3 text-right tabular-nums">{formatSeconds(account.parts_s[key])}</td>
              <td className="py-2 text-right tabular-nums">{formatPct(account.parts_pct[key])}</td>
            </tr>
          ))}
          <tr>
            <th scope="row" className="pt-2 font-semibold">Whole recording</th>
            <td className="pt-2 pr-3 text-right font-semibold tabular-nums">{formatSeconds(account.accounted_s)}</td>
            <td className="pt-2 text-right font-semibold">100%</td>
          </tr>
        </tbody>
      </table>
      {account.consistent ? null : (
        <p role="alert" className="mt-3 rounded-xl bg-amber-50 px-4 py-3 text-sm text-amber-950">
          Some figures of this report do not agree with each other: {account.disagreements.map((row) => `${row.name} shows ${formatSeconds(row.shown_s)}, the timeline has ${formatSeconds(row.timeline_s)}`).join("; ")}. Trust this table.
        </p>
      )}
    </ChartCard>
  );
}
