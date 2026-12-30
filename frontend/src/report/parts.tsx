import type { ReactNode } from "react";
import type { AnalyticsResult } from "../types";

export type Correct = (corrections: Array<Record<string, string | number>>, replace?: boolean) => void;
export type NameOf = (id: string | null | undefined) => string;
export type Participation = NonNullable<AnalyticsResult["participation"]>;
export type Lesson = NonNullable<AnalyticsResult["lesson_analytics"]>;

/** Listed for completeness, but no answer was expected or a person said it is no question. */
const NOT_COUNTED = new Set(["rhetorical", "reported", "rejected"]);
export const isCounted = (type: string | undefined) => !NOT_COUNTED.has(type ?? "");

export function Card({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-2xl border border-line bg-panel p-5 shadow-sm">
      <p className="text-sm text-muted">{label}</p>
      <p className="mt-2 text-2xl font-semibold tracking-tight">{value}</p>
      {hint ? <p className="mt-1 text-xs text-muted">{hint}</p> : null}
    </div>
  );
}

export function ChartCard({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="rounded-2xl border border-line bg-panel p-5 shadow-sm">
      <h2 className="mb-4 text-lg font-semibold">{title}</h2>
      {children}
    </section>
  );
}

export function Meta({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-muted">{label}</dt>
      <dd className="font-medium">{value}</dd>
    </div>
  );
}

export function Legend({ color, label }: { color: string; label: string }) {
  return (
    <span className="inline-flex items-center gap-2">
      <span className="h-2.5 w-2.5 rounded-sm" style={{ backgroundColor: color }} />
      {label}
    </span>
  );
}

export const smallButton = "text-xs font-medium text-muted underline";
