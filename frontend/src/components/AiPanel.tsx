import { useCallback, useEffect, useState } from "react";
import {
  deleteInsight,
  errorText,
  getAiStatus,
  listInsights,
  requestInsight,
  type AiStatus,
  type Insight,
  type InsightScope,
  type QuizDraftItem,
} from "../learningApi";
import { buttonClass, Empty, ErrorNote, inputClass, Panel, quietButton } from "./ui";

export interface AiAction {
  kind: string;
  label: string;
  needs?: "question" | "topic";
  placeholder?: string;
}

const isActive = (row: Insight) => row.status === "queued" || row.status === "running";

export function AiPanel({
  title = "AI assistant",
  scope,
  scopeId,
  actions,
  canRequest = true,
  onUseQuiz,
}: {
  title?: string;
  scope: InsightScope;
  scopeId: string;
  actions: AiAction[];
  canRequest?: boolean;
  onUseQuiz?: (items: QuizDraftItem[]) => void;
}) {
  const [status, setStatus] = useState<AiStatus | null>(null);
  const [rows, setRows] = useState<Insight[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(
    () =>
      listInsights(scope, scopeId)
        .then(setRows)
        .catch((err: unknown) => setError(errorText(err, "Could not load AI results."))),
    [scope, scopeId],
  );

  useEffect(() => {
    getAiStatus()
      .then(setStatus)
      .catch(() => setStatus({ enabled: false, ready: false, model: null, reason: "AI status is unavailable." }));
    void refresh();
  }, [refresh]);

  const waiting = rows.some(isActive);
  useEffect(() => {
    if (!waiting) return;
    const timer = window.setInterval(() => void refresh(), 4000);
    return () => window.clearInterval(timer);
  }, [waiting, refresh]);

  const labels = Object.fromEntries(actions.map((action) => [action.kind, action.label]));
  const textAction = actions.find((action) => action.needs);

  const run = async (action: AiAction) => {
    setBusy(true);
    setError(null);
    try {
      const value = text.trim();
      const extra = action.needs === "question" ? { question: value } : action.needs === "topic" ? { topic: value } : {};
      const row = await requestInsight({ kind: action.kind, scope_type: scope, scope_id: scopeId, ...extra });
      setRows((current) => [row, ...current]);
    } catch (err) {
      setError(errorText(err, "Could not start the request."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Panel
      title={title}
      aside={status?.ready ? <span className="text-xs text-muted">{status.model}, running on this server</span> : null}
    >
      {status && !status.ready ? <Empty>AI features are off. {status.reason}</Empty> : null}
      {status?.ready && canRequest ? (
        <div className="space-y-3">
          {textAction ? (
            <input
              aria-label="Topic or question"
              value={text}
              maxLength={120}
              onChange={(event) => setText(event.target.value)}
              placeholder={textAction.placeholder}
              className={inputClass}
            />
          ) : null}
          <div className="flex flex-wrap gap-2">
            {actions.map((action, index) => (
              <button
                key={action.kind}
                type="button"
                disabled={busy || waiting || (Boolean(action.needs) && text.trim().length < 2)}
                onClick={() => void run(action)}
                className={index === 0 ? buttonClass : quietButton}
              >
                {action.label}
              </button>
            ))}
          </div>
          <p className="text-xs leading-5 text-muted">
            Each request takes about one to two minutes and waits while a recording is being analysed. Text stays on this server.
          </p>
        </div>
      ) : null}
      <div className="mt-4 space-y-4">
        <ErrorNote message={error} />
        {rows.map((row) => (
          <InsightCard
            key={row.insight_id}
            row={row}
            label={labels[row.kind] ?? row.kind.replaceAll("_", " ")}
            onUseQuiz={onUseQuiz}
            onDelete={
              canRequest && !isActive(row)
                ? () => {
                    deleteInsight(row.insight_id)
                      .then(refresh)
                      .catch((err: unknown) => setError(errorText(err, "Could not delete this result.")));
                  }
                : undefined
            }
          />
        ))}
      </div>
    </Panel>
  );
}

export function InsightCard({
  row,
  label,
  onUseQuiz,
  onDelete,
}: {
  row: Insight;
  label: string;
  onUseQuiz?: (items: QuizDraftItem[]) => void;
  onDelete?: () => void;
}) {
  const payload = row.payload;
  const about = row.request?.question || row.request?.topic;
  const cited = row.sources.filter((source) => source.cited);
  return (
    <article className="rounded-2xl border border-line p-5" aria-busy={isActive(row)}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <h3 className="font-semibold">
          {label}
          {about ? <span className="font-normal text-muted">: {about}</span> : null}
        </h3>
        {onDelete ? (
          <button type="button" onClick={onDelete} className="text-xs font-medium text-muted underline">
            Delete
          </button>
        ) : null}
      </div>
      {row.status === "queued" ? <Empty>Waiting for its turn…</Empty> : null}
      {row.status === "running" ? <Empty>Writing…</Empty> : null}
      {row.status === "failed" ? <p className="mt-2 text-sm text-danger">{row.error}</p> : null}
      {payload ? (
        <div className="mt-3 space-y-3 text-sm leading-6">
          {payload.found_in_sources === false ? <p>The uploaded material does not answer this.</p> : null}
          {payload.summary ? <p>{payload.summary}</p> : null}
          <ul className="list-disc space-y-2 pl-5">
            {[...(payload.key_points ?? []), ...(payload.objectives ?? [])].map((item) => (
              <li key={item.text}>
                {item.text} <Cites ids={item.source_ids} />
              </li>
            ))}
            {(payload.points ?? []).map((point) => (
              <li key={point.text ?? point.action}>
                {point.text ?? <strong className="font-semibold">{point.action}</strong>} {point.reason} <Cites ids={point.source_ids} />
                {point.idea ? <span className="block text-muted">AI idea: {point.idea}</span> : null}
              </li>
            ))}
            {(payload.steps ?? []).map((step) => (
              <li key={step.activity}>
                <strong className="font-semibold">{step.topic}:</strong> {step.activity} <Cites ids={step.source_ids} />
              </li>
            ))}
          </ul>
          {payload.concepts?.length ? <p>Key concepts: {payload.concepts.join(", ")}</p> : null}
          {(payload.questions ?? []).map((question, index) => (
            <div key={question.question} className="rounded-xl bg-canvas p-4">
              <p className="font-medium">
                {index + 1}. {question.question} <Cites ids={question.source_ids} />
              </p>
              <ol className="mt-2 list-[upper-alpha] pl-6">
                {question.options.map((option) => (
                  <li key={option}>{option}</li>
                ))}
              </ol>
              <details className="mt-2">
                <summary className="cursor-pointer text-muted">Suggested answer</summary>
                {String.fromCharCode(65 + question.answer_index)}. Check it against the source before use.
              </details>
            </div>
          ))}
          {onUseQuiz && payload.questions?.length ? (
            <button
              type="button"
              className={quietButton}
              onClick={() =>
                onUseQuiz((payload.questions ?? []).map((q) => ({ topic: q.topic, prompt: q.question, options: q.options, correct_index: -1, suggested_index: q.answer_index })))
              }
            >
              Check and save as a quiz
            </button>
          ) : null}
          {cited.length ? (
            <details>
              <summary className="cursor-pointer text-muted">Sources ({cited.length})</summary>
              <ul className="mt-2 space-y-2">
                {cited.map((source) => (
                  <li key={source.id} className="rounded-xl bg-canvas p-3">
                    <span className="font-medium">
                      {source.id} · {source.label}
                    </span>
                    <br />
                    {source.text}
                  </li>
                ))}
              </ul>
            </details>
          ) : null}
          <p className="text-xs leading-5 text-muted">
            {payload.disclaimer}
            {payload.note ? ` ${payload.note}` : ""}
            {payload.removed_unsupported ? ` ${payload.removed_unsupported} unsupported statement(s) were removed.` : ""}
          </p>
        </div>
      ) : null}
    </article>
  );
}

function Cites({ ids }: { ids?: string[] }) {
  return ids?.length ? <span className="whitespace-nowrap text-xs text-muted">[{ids.join(", ")}]</span> : null;
}
