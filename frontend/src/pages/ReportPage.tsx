import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ApiError, downloadReportPdf, getReport, reanalyse, submitSpeakerCorrections } from "../api";
import { AiPanel } from "../components/AiPanel";
import { ClipButton } from "../components/ClipButton";
import { ErrorNote } from "../components/ui";
import { formatClock, formatPct, formatSeconds } from "../lib/format";
import { voiceSamples } from "../lib/turns";
import { LessonPanel } from "../report/LessonPanel";
import { Card, ChartCard, isCounted, Legend, Meta } from "../report/parts";
import { ParticipationPanel } from "../report/ParticipationPanel";
import { NotCounted, QuestionList } from "../report/QuestionReview";
import { TimeAccount } from "../report/TimeAccount";
import { TranscriptPanel } from "../report/TranscriptPanel";
import type { ReportPayload, TimelineTurn } from "../types";

const ReportCharts = lazy(() => import("../report/ReportCharts"));

export function ReportPage() {
  const { sessionId = "" } = useParams();
  const [payload, setPayload] = useState<ReportPayload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const navigate = useNavigate();
  const [correctionSpeaker, setCorrectionSpeaker] = useState("");
  const [correctionRole, setCorrectionRole] = useState("");
  const [mergeInto, setMergeInto] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  const loadReport = useCallback(
    (isCurrent: () => boolean = () => true) =>
      getReport(sessionId)
        .then((body) => {
          if (isCurrent()) setPayload(body);
        })
        .catch((err: unknown) => {
          if (isCurrent()) setError(err instanceof ApiError ? err.message : "Could not load the report.");
        }),
    [sessionId],
  );

  useEffect(() => {
    let current = true;
    setPayload(null);
    setError(null);
    void loadReport(() => current); // a slow answer for the previous class must not replace this one
    return () => {
      current = false;
    };
  }, [loadReport]);

  const correct = (corrections: Array<Record<string, string | number>>, replace = false) => {
    setProblem(null);
    setNotice(null);
    submitSpeakerCorrections(sessionId, corrections, replace)
      .then(() => {
        setNotice(replace ? "All corrections were removed. The report shows the automated result again." : "Saved. All numbers were recalculated. The automated result is kept.");
        setCorrectionSpeaker("");
        setCorrectionRole("");
        setMergeInto("");
        return loadReport();
      })
      .catch((err: unknown) => setProblem(err instanceof ApiError ? err.message : "Could not save the correction."));
  };

  const result = payload?.result;
  const metrics = result?.metrics;
  const counted = useMemo(() => (result?.questions ?? []).filter((q) => isCounted(q.question_type)), [result]);
  const notCounted = (result?.questions ?? []).filter((q) => !isCounted(q.question_type));
  const teacherQuestions = counted.filter((q) => q.asker_role === "teacher");
  const studentQuestions = counted.filter((q) => q.asker_role === "student");
  const unclearQuestions = counted.filter((q) => q.asker_role !== "teacher" && q.asker_role !== "student");

  if (error) {
    return <p className="rounded-xl bg-red-50 px-4 py-3 text-danger">{error}</p>;
  }
  if (!payload || !result || !metrics) {
    return <p className="text-muted">Loading the analytics report…</p>;
  }

  const confidence = result.meta.methods?.teacher_confidence;
  const names = Object.fromEntries((result.speaker_intelligence?.profiles ?? []).map((p) => [p.speaker_id, p.anonymous_label || p.speaker_id]));
  const nameOf = (id: string | null | undefined) => (id && names[id]) || (id === "UNKNOWN" || !id ? "Unclear voice" : id);
  const students = result.speakers.filter((speaker) => speaker.role === "student" && speaker.speaker_id !== "SX");
  const corrected = Boolean(result.speaker_review?.manual_corrections_applied);
  const unanswered = result.participation?.unanswered_teacher_questions ?? [];
  const otherVoices = result.speakers.filter((speaker) => speaker.role !== "student" && speaker.role !== "teacher").length;
  const shared = { sessionId, nameOf, correct, participation: result.participation };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-accent">{payload.session.reanalysis_of ? "Repeat analysis" : "Class report"}</p>
          <h1 className="mt-1 text-3xl font-semibold tracking-tight">{payload.session.title}</h1>
          <p className="mt-2 max-w-3xl text-sm leading-6 text-muted">{payload.disclaimer}</p>
        </div>
        <div className="no-print flex flex-wrap gap-2">
          <button
            type="button"
            className="rounded-xl border border-line bg-white px-4 py-2 text-sm font-medium"
            onClick={() => downloadJson(payload)}
          >
            Download JSON report
          </button>
          <button
            type="button"
            className="rounded-xl border border-line bg-white px-4 py-2 text-sm font-medium"
            onClick={() => {
              void downloadReportPdf(sessionId).catch((err: unknown) =>
                setProblem(err instanceof ApiError ? err.message : "Could not download the PDF report."),
              );
            }}
          >
            Download PDF report
          </button>
          <button
            type="button"
            className="rounded-xl border border-line bg-white px-4 py-2 text-sm font-medium"
            onClick={() => window.print()}
          >
            Print this page
          </button>
          <Link to={`/annotate/${sessionId}`} className="rounded-xl border border-line bg-white px-4 py-2 text-sm font-medium">
            Check the accuracy
          </Link>
          {payload.session.can_edit ? (
            <button
              type="button"
              className="rounded-xl border border-line bg-white px-4 py-2 text-sm font-medium"
              onClick={() => {
                if (!window.confirm("Analyse this recording again as a separate report? This report stays as it is.")) return;
                reanalyse(sessionId)
                  .then((session) => navigate(`/processing/${session.session_id}`))
                  .catch((err: unknown) => setProblem(err instanceof ApiError ? err.message : "Could not start the analysis."));
              }}
            >
              Analyse again
            </button>
          ) : null}
        </div>
      </div>
      <ErrorNote message={problem} />
      {notice ? (
        <p role="status" className="rounded-2xl bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          {notice}
        </p>
      ) : null}

      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        <Card label="Total class duration" value={formatClock(result.meta.duration_s)} />
        <Card label="Teacher talk time" value={`${formatSeconds(metrics.teacher_talk_s)} · ${formatPct(metrics.teacher_talk_pct)}`} />
        <Card label="Student talk time" value={`${formatSeconds(metrics.student_talk_s)} · ${formatPct(metrics.student_talk_pct)}`} />
        <Card label="Silence / other" value={`${formatSeconds(metrics.silence_s)} · ${formatPct(metrics.silence_pct)}`} />
        <Card
          label="Teacher questions"
          value={String(metrics.questions_teacher ?? 0)}
          hint={`${unanswered.length} without a detected student reply within 8 seconds. Quiet and one-word replies can be missed`}
        />
        <Card
          label="Wait before a student replied"
          value={metrics.wait_time_avg_s == null ? "—" : metrics.wait_time_avg_s < 0.5 ? "under 0.5 s" : formatSeconds(metrics.wait_time_avg_s)}
          hint="Average, counted only when the teacher stayed quiet"
        />
        <Card label="Student questions" value={String(metrics.questions_student ?? 0)} />
        <Card
          label="Student voices told apart"
          value={students.length ? `at least ${students.length}` : "0"}
          hint={`Similar or quiet voices are often merged, so this is not a head count${otherVoices ? `. ${otherVoices} more ${otherVoices === 1 ? "voice is" : "voices are"} not part of the class` : ""}`}
        />
        <Card label="Speech nobody could be named for" value={formatSeconds(metrics.uncertain_s ?? 0)} />
      </section>

      <VoiceCheck
        sessionId={sessionId}
        payload={payload}
        nameOf={nameOf}
        onTeacher={(id) =>
          correct([
            ...result.speakers.filter((row) => row.role === "teacher" && row.speaker_id !== id).map((row) => ({ action: "set_role", speaker_id: row.speaker_id, role: "student" })),
            { action: "set_role", speaker_id: id, role: "teacher" },
          ])
        }
      />

      {result.accounting ? <TimeAccount account={result.accounting} /> : null}

      <ChartCard title="Teacher and student speaking turns">
        <Timeline turns={result.timeline} duration={result.meta.duration_s} />
      </ChartCard>

      {result.participation ? <ParticipationPanel participation={result.participation} nameOf={nameOf} duration={result.meta.duration_s} /> : null}

      <section className="grid gap-4 lg:grid-cols-2">
        <QuestionList title="Teacher questions" questions={teacherQuestions} {...shared} />
        <QuestionList title="Student questions" questions={studentQuestions} {...shared} />
      </section>
      {unclearQuestions.length ? <QuestionList title="Questions from an unclear voice" questions={unclearQuestions} {...shared} /> : null}
      <NotCounted questions={notCounted} {...shared} />
      {counted.length ? (
        <Suspense fallback={<p className="text-sm text-muted">Loading the question charts…</p>}>
          <ReportCharts metrics={metrics} questions={counted} />
        </Suspense>
      ) : null}

      {result.meta.methods?.speaker_count_uncertain ? (
        <p className="rounded-xl bg-amber-50 px-4 py-3 text-sm text-amber-950">
          Review warning: automatic speaker-count selection was close to another candidate. The predicted speaker count may be unreliable.
        </p>
      ) : null}

      {result.speakers.some((speaker) => speaker.total_speech_s < 5) ? (
        <p className="rounded-xl bg-amber-50 px-4 py-3 text-sm text-amber-950">
          Review warning: at least one predicted speaker has less than 5 seconds of attributed speech. The predicted speaker count may be unreliable.
        </p>
      ) : null}

      <TranscriptPanel sessionId={sessionId} result={result} nameOf={nameOf} correct={correct} />

      {result.lesson_analytics ? <LessonPanel sessionId={sessionId} session={payload.session} lesson={result.lesson_analytics} onChanged={loadReport} /> : null}

      <div className="no-print">
        <AiPanel
          title="AI notes on this lesson"
          scope="session"
          scopeId={sessionId}
          actions={[
            { kind: "lesson_summary", label: "Summarise the lesson" },
            { kind: "teacher_recommendations", label: "Suggest next steps" },
          ]}
        />
      </div>

      {result.speaker_intelligence ? (
        <ChartCard title="Correct the voices">
          <p className="mb-3 text-sm leading-6 text-muted">
            Names such as S1 are automatic labels, not people. Change the role of a voice, or join two voices that belong to one person. Every number on this page follows.
          </p>
          <ul className="space-y-2 text-sm">
            {result.speaker_intelligence.profiles.map((profile) => (
              <li key={profile.speaker_id} className="flex justify-between gap-4 rounded-xl bg-canvas px-4 py-3">
                <span>
                  {nameOf(profile.speaker_id)}
                  {profile.uncertain ? <span className="text-muted"> · {profile.doubts?.length ? profile.doubts.join(", ") : "check this voice"}</span> : ""}
                </span>
                <span>
                  {formatSeconds(profile.talk_s)} · {profile.turn_count} turns
                </span>
              </li>
            ))}
          </ul>
          <form
            className="no-print mt-4 grid gap-3 md:grid-cols-4"
            onSubmit={(event) => {
              event.preventDefault();
              if (!correctionSpeaker || (!correctionRole && !mergeInto)) {
                setProblem("Choose a voice, and a role or a voice to join it with.");
                return;
              }
              // Join first. A chosen role then belongs to the voice that is left.
              correct([
                ...(mergeInto ? [{ action: "merge", speaker_id: correctionSpeaker, into_speaker_id: mergeInto }] : []),
                ...(correctionRole ? [{ action: "set_role", speaker_id: mergeInto || correctionSpeaker, role: correctionRole }] : []),
              ]);
            }}
          >
            <select aria-label="Voice to correct" value={correctionSpeaker} onChange={(event) => setCorrectionSpeaker(event.target.value)} className="rounded-xl border border-line px-3 py-2">
              <option value="">Voice to correct</option>
              {result.speakers.map((speaker) => (
                <option key={speaker.speaker_id} value={speaker.speaker_id}>
                  {nameOf(speaker.speaker_id)}
                </option>
              ))}
            </select>
            <select aria-label="Role" value={correctionRole} onChange={(event) => setCorrectionRole(event.target.value)} className="rounded-xl border border-line px-3 py-2">
              <option value="">Keep its role</option>
              <option value="teacher">Teacher</option>
              <option value="student">Student</option>
            </select>
            <select aria-label="Join with" value={mergeInto} onChange={(event) => setMergeInto(event.target.value)} className="rounded-xl border border-line px-3 py-2">
              <option value="">Do not join it</option>
              {result.speakers.filter((speaker) => speaker.speaker_id !== correctionSpeaker).map((speaker) => (
                <option key={speaker.speaker_id} value={speaker.speaker_id}>
                  Join with {nameOf(speaker.speaker_id)}
                </option>
              ))}
            </select>
            <button type="submit" className="rounded-xl bg-accent px-4 py-2 text-sm font-semibold text-white">
              Save correction
            </button>
          </form>
          {corrected ? (
            <button
              type="button"
              className="no-print mt-3 text-sm font-medium text-muted underline"
              onClick={() => {
                if (window.confirm("Remove every correction and show the automated result again?")) correct([], true);
              }}
            >
              Undo all corrections
            </button>
          ) : null}
        </ChartCard>
      ) : null}

      {result.video_analytics ? (
        <ChartCard title="Video">
          <p className="text-sm text-muted">
            {{ completed: "Analysed", skipped: "Not analysed", failed: "Not analysed" }[result.video_analytics.status] ?? "Not analysed"}
            {result.video_analytics.reason ? ` · ${result.video_analytics.reason}` : ""}
          </p>
          {result.video_analytics.visible_people ? (
            <p className="mt-2 text-sm">
              People in view: usually {result.video_analytics.visible_people.typical}, at most {result.video_analytics.visible_people.most}.{" "}
              <span className="text-muted">{result.video_analytics.visible_people.note}</span>
            </p>
          ) : null}
          {result.video_analytics.hand_raises?.status === "completed" ? (
            <div className="mt-3 text-sm leading-6">
              <p>
                Possible hand raises: {result.video_analytics.hand_raises.event_count}, of which {result.video_analytics.hand_raises.near_a_question} came during or just after a teacher question.{" "}
                <span className="text-muted">{result.video_analytics.hand_raises.note}</span>
              </p>
              {result.video_analytics.hand_raises.events?.length ? (
                <p className="mt-1 text-muted">
                  At {result.video_analytics.hand_raises.events.slice(0, 40).map((event) => formatClock(event.start_s)).join(", ")}
                </p>
              ) : null}
            </div>
          ) : null}
          {result.video_analytics.disclaimer ? <p className="mt-2 text-sm text-muted">{result.video_analytics.disclaimer}</p> : null}
        </ChartCard>
      ) : null}

      <Accuracy sessionId={sessionId} payload={payload} />

      <details className="rounded-2xl border border-line bg-panel p-5 shadow-sm">
        <summary className="cursor-pointer text-lg font-semibold">How this report was made</summary>
        {result.speaker_review?.notes.length ? (
          <ul className="mt-4 list-disc space-y-1 pl-5 text-sm text-muted">
            {result.speaker_review.notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        ) : null}
        <dl className="mt-4 grid gap-3 text-sm sm:grid-cols-2">
          <Meta label="Source" value={[payload.session.source_type, payload.session.original_filename].filter(Boolean).join(" · ") || "—"} />
          <Meta label="Transcription model" value={result.meta.models?.asr ?? payload.session.asr_model ?? "—"} />
          <Meta label="Voice separation" value={`${result.meta.methods?.clustering ?? "—"}, ${result.meta.methods?.speaker_count ?? "—"}`} />
          <Meta label="Teacher rule" value={result.meta.methods?.teacher_rule ?? "—"} />
          <Meta label="How sure the teacher choice is" value={result.meta.methods?.teacher_rule === "microphone_reference" ? "Confirmed by the teacher's microphone" : confidence == null ? "Not measured for this recording" : `${confidence.toFixed(2)} of 1.00`} />
          <Meta label="Teacher microphone" value={result.speaker_review?.teacher_reference ?? "unavailable"} />
          <Meta label="Processing time" value={formatSeconds(result.meta.pipeline_wall_s)} />
          <Meta label="Corrected by a person" value={corrected ? "Yes" : "No"} />
        </dl>
      </details>
    </div>
  );
}

/** Which voice is the teacher is the choice everything else depends on, so let a person check it by ear. */
function VoiceCheck({
  sessionId,
  payload,
  nameOf,
  onTeacher,
}: {
  sessionId: string;
  payload: ReportPayload;
  nameOf: (id: string) => string;
  onTeacher: (id: string) => void;
}) {
  const result = payload.result;
  const [all, setAll] = useState(false);
  const samples = voiceSamples(
    result.speakers.filter((speaker) => speaker.speaker_id !== "SX").sort((a, b) => Number(b.role === "teacher") - Number(a.role === "teacher") || b.total_speech_s - a.total_speech_s),
    result.timeline,
  );
  if (samples.length < 2) return null;
  const review = result.speaker_review;
  const doubt = result.meta.methods?.teacher_uncertain;
  return (
    <section className="no-print rounded-2xl border border-line bg-panel p-5 shadow-sm">
      <h2 className="text-lg font-semibold">Is the right voice marked as the teacher?</h2>
      <p className="mt-1 text-sm leading-6 text-muted">
        {review?.manual_corrections_applied
          ? "A person has corrected the voices."
          : review?.teacher_reference === "matched"
            ? "The teacher's own microphone agrees with this choice."
            : doubt
              ? "The automatic choice is unsure for this class. Play each voice and check."
              : "The choice is automatic. In a discussion, a student who talks a lot can be taken for the teacher. Play each voice and check."}
      </p>
      <ul className="mt-4 flex flex-wrap gap-3 text-sm">
        {(all ? samples : samples.slice(0, 6)).map(({ speaker, start, end }) => (
          <li key={speaker.speaker_id} className="flex items-center gap-3 rounded-xl bg-canvas px-4 py-3">
            <ClipButton sessionId={sessionId} start={start} end={end} label={nameOf(speaker.speaker_id)} />
            <span className="font-medium">{nameOf(speaker.speaker_id)}</span>
            <span className="text-muted">{formatSeconds(speaker.total_speech_s)}</span>
            {speaker.role === "teacher" ? null : (
              <button type="button" className="text-xs font-medium text-accent underline" onClick={() => onTeacher(speaker.speaker_id)}>
                This is the teacher
              </button>
            )}
          </li>
        ))}
      </ul>
      {samples.length > 6 && !all ? (
        <button type="button" className="mt-3 text-sm font-medium text-muted underline" onClick={() => setAll(true)}>
          Show {samples.length - 6} more voices
        </button>
      ) : null}
    </section>
  );
}

function Accuracy({ sessionId, payload }: { sessionId: string; payload: ReportPayload }) {
  const evaluation = payload.result.evaluation;
  const share = (value: number | null | undefined) => (value == null ? "—" : `${Math.round(value * 1000) / 10}%`);
  return (
    <ChartCard title="Accuracy of this report">
      {evaluation?.available ? (
        <div className="space-y-3 text-sm leading-6">
          {(evaluation.warnings ?? []).map((warning) => (
            <p key={warning} className="rounded-xl bg-amber-50 px-4 py-3 text-amber-950">
              {warning}
            </p>
          ))}
          <p className="text-muted">Measured against a person's annotation of this class, before any correction. It says nothing about other classes.</p>
          <ul className="list-disc space-y-1 pl-5">
            <li>Speech time that is missed, invented, or given to the wrong voice: {share(evaluation.diarization?.der)}</li>
            <li>Teacher speech recognised as the teacher: {share(evaluation.roles?.teacher.found)}</li>
            <li>Student speech recognised as a student: {share(evaluation.roles?.student.found)}</li>
            {evaluation.roles?.student.short_turns.count ? (
              <li>
                Student answers of two seconds or less: {evaluation.roles.student.short_turns.right_role} of {evaluation.roles.student.short_turns.count} recognised
              </li>
            ) : null}
            {evaluation.transcription ? <li>Words that are wrong, missing, or added: {share(evaluation.transcription.wer)}</li> : null}
            {evaluation.questions?.available ? <li>Teacher questions found: {share(evaluation.questions.teacher?.recall)}</li> : null}
            <li>
              Talk time is off by {formatSeconds(evaluation.talk_time?.teacher_abs_error_s)} for the teacher and {formatSeconds(evaluation.talk_time?.student_abs_error_s)} for students
            </li>
          </ul>
        </div>
      ) : (
        <p className="text-sm leading-6 text-muted">
          Nobody has checked this class by ear yet, so its accuracy is unknown. Listening to five minutes and marking who speaks is enough for a first figure.
        </p>
      )}
      <Link to={`/annotate/${sessionId}`} className="no-print mt-4 inline-block text-sm font-medium text-accent">
        {evaluation?.available ? "Open the annotation" : "Annotate this class"}
      </Link>
    </ChartCard>
  );
}

function turnFill(role: string): string {
  if (role === "teacher") return "#e73072";
  if (role === "student") return "#1f7a5c";
  if (role === "unknown" || role === "unassigned") return "#c9842a";
  return "#d5dbe1";
}

function Timeline({ turns, duration }: { turns: TimelineTurn[]; duration: number }) {
  const total = Math.max(duration, 1);
  if (!turns.length) {
    return <p className="text-sm text-muted">No speaking turns were returned for this report.</p>;
  }
  return (
    <div>
      <svg
        className="h-10 w-full overflow-hidden rounded-lg border border-line bg-white"
        viewBox={`0 0 ${total} 10`}
        preserveAspectRatio="none"
        role="img"
        aria-label="Teacher and student speaking turns"
      >
        {turns.map((turn, index) => {
          const start = Math.max(0, Number(turn.start_s) || 0);
          const end = Math.max(start, Number(turn.end_s) || start);
          const width = Math.max(end - start, total * 0.0015);
          return (
            <rect
              key={`${start}-${index}`}
              x={start}
              y={0}
              width={width}
              height={10}
              fill={turnFill(turn.role)}
            >
              <title>{`${turn.role} ${start.toFixed(1)}–${end.toFixed(1)}s`}</title>
            </rect>
          );
        })}
      </svg>
      <div className="mt-3 flex flex-wrap gap-4 text-xs text-muted">
        <Legend color="#e73072" label="Teacher" />
        <Legend color="#1f7a5c" label="Student" />
        <Legend color="#c9842a" label="Uncertain" />
        <Legend color="#d5dbe1" label="Silence / other" />
      </div>
    </div>
  );
}

function downloadJson(payload: ReportPayload) {
  const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `interactiq-${payload.session.session_id}.json`;
  link.click();
  URL.revokeObjectURL(url);
}
