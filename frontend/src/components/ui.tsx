import type { ReactNode } from "react";
import type { TopicStatus } from "../learningApi";

export const inputClass = "w-full rounded-2xl border border-line px-4 py-2.5 text-sm";
export const buttonClass = "rounded-full bg-accent px-5 py-2.5 text-sm font-semibold text-white disabled:opacity-60";
export const quietButton = "rounded-full border border-line bg-white px-4 py-2 text-sm font-medium disabled:opacity-60";

export function Panel({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <section className="rounded-[28px] border border-line bg-white p-6">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-xl font-semibold">{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  );
}

export function ErrorNote({ message }: { message: string | null }) {
  return message ? (
    <p role="alert" className="rounded-2xl bg-red-50 px-4 py-3 text-sm text-danger">
      {message}
    </p>
  ) : null;
}

export function Table({ head, children }: { head: string[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[36rem] text-left text-sm">
        <thead className="text-muted">
          <tr>
            {head.map((name, index) => (
              <th key={`${name}-${index}`} scope="col" className="pb-2 pr-4 font-medium">
                {name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export function Remove({ label, confirm, onConfirm, text = "Delete" }: { label: string; confirm: string; onConfirm: () => void; text?: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      className="text-xs font-medium text-muted underline"
      onClick={() => {
        if (window.confirm(confirm)) onConfirm();
      }}
    >
      {text}
    </button>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="text-sm leading-6 text-muted">{children}</p>;
}

const STATUS: Record<TopicStatus, [string, string]> = {
  strong: ["Strong", "bg-emerald-50 text-emerald-800"],
  secure: ["Secure", "bg-emerald-50 text-emerald-800"],
  developing: ["Developing", "bg-amber-50 text-amber-900"],
  needs_support: ["Needs support", "bg-red-50 text-danger"],
  revise: ["Revise", "bg-red-50 text-danger"],
  not_enough_evidence: ["Not enough evidence", "bg-slate-100 text-muted"],
};

export function StatusTag({ status }: { status: TopicStatus }) {
  const [label, tone] = STATUS[status];
  return <span className={`inline-block whitespace-nowrap rounded-full px-3 py-1 text-xs font-medium ${tone}`}>{label}</span>;
}

export const pct = (value: number | null | undefined) => (value == null ? "—" : `${Math.round(value * 10) / 10}%`);
export const count = (value: number, one: string) => `${value} ${one}${value === 1 ? "" : "s"}`;
export const change = (value: number | null | undefined) => (value == null ? "—" : `${value > 0 ? "+" : ""}${value} pts`);
/** A date without a time is a calendar day. Reading it as UTC would show the day before in America. */
export const day = (value: string | null | undefined) =>
  value ? new Date(/^\d{4}-\d{2}-\d{2}$/.test(value) ? `${value}T00:00` : value).toLocaleDateString() : "—";
/** Today in this place, for a date field. */
export const today = () => {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
};
