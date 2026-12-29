import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ApiError, downloadReportPdf, getReport, reanalyse, submitSpeakerCorrections } from "../api";
import { AiPanel } from "../components/AiPanel";
import { ClipButton } from "../components/ClipButton";
import { ErrorNote } from "../components/ui";
import { formatClock, formatPct, formatSeconds } from "../lib/format";
import { transcriptTurns, voiceSamples } from "../lib/turns";
import type { Question, ReportPayload, TimelineTurn } from "../types";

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
  // "..., right?" expects no answer. It is mentioned but not counted.
  const counted = result?.questions.filter((q) => q.question_type !== "rhetorical") ?? [];
  const checkIns = (result?.questions.length ?? 0) - counted.length;
  const teacherQuestions = counted.filter((q) => q.asker_role === "teacher");
  const studentQuestions = counted.filter((q) => q.asker_role === "student");
  const unclearQuestions = counted.filter((q) => q.asker_role !== "teacher" && q.asker_role !== "student");
  const talkData = useMemo(
    () => [
      { name: "Teacher", seconds: metrics?.teacher_talk_s ?? 0 },
      { name: "Students", seconds: metrics?.student_talk_s ?? 0 },
      { name: "Silence / other", seconds: metrics?.silence_s ?? 0 },
      { name: "Uncertain", seconds: metrics?.uncertain_s ?? 0 },
    ],
    [metrics],
  );
  const questionData = [
    { name: "Teacher", count: metrics?.questions_teacher ?? 0 },
    { name: "Student", count: metrics?.questions_student ?? 0 },
  ];
  const questionScatter = counted.map((question) => ({
    time: Number(question.start_s.toFixed(1)),
    role: question.asker_role === "teacher" ? 2 : question.asker_role === "student" ? 1 : 0,
    text: question.text,
  }));
  const transcript = useMemo(() => transcriptTurns(result?.timeline ?? [], result?.words ?? []), [result]);

  if (error) {
    return <p className="rounded-xl bg-red-50 px-4 py-3 text-danger">{error}</p>;
  }
  if (!payload || !result || !metrics) {
    return <p className="text-muted">Loading the analytics report…</p>;
  }

  const confidence = result.meta.methods?.teacher_confidence;
  const names = Object.fromEntries((result.speaker_intelligence?.profiles ?? []).map((p) => [p.speaker_id, p.anonymous_label || p.speaker_id]));
  const nameOf = (id: string | null | undefined) => (id && names[id]) || (id === "UNKNOWN" || !id ? "Unclear voice" : id);
  const students = result.speakers.filter((speaker) => speaker.role === "student");
  const corrected = Boolean(result.speaker_review?.manual_corrections_applied);
  const unanswered = result.participation?.unanswered_teacher_questions ?? [];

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
          hint="Similar or quiet voices are often merged, so this is not a head count"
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

      <section className="grid gap-4 lg:grid-cols-2">
        <ChartCard title="Teacher vs student talk time">
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={talkData}>
              <CartesianGrid stroke="#e4e9f1" vertical={false} />
              <XAxis dataKey="name" />
              <YAxis />
              <Tooltip />
              <Bar dataKey="seconds" fill="#3157d5" radius={[6, 6, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>
        <ChartCard title="Question distribution">
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={questionData}>
              <CartesianGrid stroke="#e4e9f1" vertical={false} />
              <XAxis dataKey="name" />
              <YAxis allowDecimals={false} />
              <Tooltip />
              <Bar dataKey="count" fill="#0f8a6a" radius={[6, 6, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>
      </section>

      <ChartCard title="Teacher and student speaking turns">
        <Timeline turns={result.timeline} duration={result.meta.duration_s} />
      </ChartCard>

      <section className="grid gap-4 lg:grid-cols-2">
        <ChartCard title="Speaker-wise participation">
          <ul className="space-y-3">
            {[...result.speakers].sort((a, b) => b.total_speech_s - a.total_speech_s).map((speaker) => (
              <li key={speaker.speaker_id}>
                <div className="mb-1 flex justify-between text-sm">
                  <span className="font-medium">
                    {nameOf(speaker.speaker_id)}
                  </span>
                  <span>{formatSeconds(speaker.total_speech_s)}</span>
                </div>
                <div className="h-2 rounded-full bg-slate-100">
                  <div
                    className={`h-2 rounded-full ${speaker.role === "teacher" ? "bg-teacher" : "bg-student"}`}
                    style={{
                      width: `${Math.min(100, (speaker.total_speech_s / Math.max(result.meta.duration_s, 1)) * 100)}%`,
                    }}
                  />
                </div>
              </li>
            ))}
          </ul>
        </ChartCard>
        <ChartCard title="Question activity over time">
          <ResponsiveContainer width="100%" height={240}>
            <ScatterChart>
              <CartesianGrid stroke="#e4e9f1" />
              <XAxis dataKey="time" name="Time" unit="s" type="number" />
              <YAxis dataKey="role" domain={[0, 2]} ticks={[0, 1, 2]} tickFormatter={(value) => ["Unclear", "Student", "Teacher"][value] ?? ""} width={70} />
              <Tooltip cursor={{ strokeDasharray: "3 3" }} />
              <Scatter data={questionScatter} fill="#3157d5" />
            </ScatterChart>
          </ResponsiveContainer>
        </ChartCard>
      </section>

      <section className="grid gap-4 lg:grid-cols-2">
        <QuestionList
          title="Teacher questions"
          questions={teacherQuestions}
          sessionId={sessionId}
          nameOf={nameOf}
          unanswered={new Set(unanswered.map((row) => row.question_id ?? ""))}
          note={checkIns ? `${checkIns} check-in${checkIns === 1 ? "" : "s"} such as "…, right?" ${checkIns === 1 ? "is" : "are"} not counted.` : undefined}
        />
        <QuestionList title="Student questions" questions={studentQuestions} sessionId={sessionId} nameOf={nameOf} />
      </section>
      {unclearQuestions.length ? <QuestionList title="Questions from an unclear voice" questions={unclearQuestions} sessionId={sessionId} nameOf={nameOf} /> : null}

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

      {result.participation ? (
        <ChartCard title="Participation measurements">
          <p className="mb-3 text-sm leading-6 text-muted">{result.participation.disclaimer}</p>
          <ul className="space-y-2 text-sm">
            {result.participation.speakers.map((speaker) => (
              <li key={speaker.speaker_id} className="rounded-xl bg-canvas px-4 py-3">
                {nameOf(speaker.speaker_id)} · {speaker.turn_count} {speaker.turn_count === 1 ? "turn" : "turns"} · average {formatSeconds(speaker.average_turn_s)} · short {speaker.short_responses} · long {speaker.long_responses}
              </li>
            ))}
          </ul>
          <p className="mt-3 text-sm text-muted">
            Student replies linked to teacher questions: {result.participation.student_responses_to_teacher_questions.length}.
            Teacher questions without a detected student reply: {result.participation.unanswered_teacher_questions.length}.
            Words between two voices: {result.participation.uncertain_word_count}.
            {result.participation.uncertain_s != null ? ` Uncertain duration: ${formatSeconds(result.participation.uncertain_s)}.` : ""}
          </p>
        </ChartCard>
      ) : null}

      <ChartCard title="Transcript with timestamps">
        <div className="max-h-[28rem] space-y-3 overflow-auto pr-2">
          {transcript.map((turn) => (
            <article key={`${turn.start}-${turn.speakerId}`} className="rounded-xl bg-canvas px-4 py-3">
              <p className="flex items-center gap-3 text-xs font-semibold text-muted">
                <ClipButton sessionId={sessionId} start={turn.start - 0.3} end={turn.end + 0.3} label={`the class at ${formatClock(turn.start)}`} />
                {formatClock(turn.start)} · {nameOf(turn.speakerId)}
                {turn.review ? " · check this part" : ""}
              </p>
              <p className="mt-1 text-sm leading-6">{turn.text || "Speech was heard, but no words were understood."}</p>
            </article>
          ))}
        </div>
      </ChartCard>

      {result.lesson_analytics ? (
        <ChartCard title="Lesson relevance">
          <p className="mb-3 text-sm leading-6 text-muted">{result.lesson_analytics.disclaimer}</p>
          {result.lesson_analytics.has_lesson_context ? (
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <Card label="Lesson relevance" value={result.lesson_analytics.lesson_relevance_pct != null ? `${result.lesson_analytics.lesson_relevance_pct}%` : "—"} />
              <Card label="On-topic" value={formatSeconds(result.lesson_analytics.on_topic_s)} />
              <Card label="Off-topic" value={formatSeconds(result.lesson_analytics.off_topic_s)} />
              <Card label="Concept coverage" value={result.lesson_analytics.concept_coverage_pct != null ? `${result.lesson_analytics.concept_coverage_pct}%` : "—"} />
            </div>
          ) : (
            <p className="text-sm text-muted">Add subject, topic, objectives, or concepts when starting the class to score lesson alignment.</p>
          )}
          {result.lesson_analytics.has_lesson_context ? (
            <div className="mt-4 space-y-3 text-sm leading-6">
              {result.lesson_analytics.covered_concepts?.length ? <p>Heard: {result.lesson_analytics.covered_concepts.join(", ")}.</p> : null}
              {result.lesson_analytics.missing_concepts?.length ? <p>Planned but not heard: {result.lesson_analytics.missing_concepts.join(", ")}.</p> : null}
              {result.lesson_analytics.objective_coverage?.length ? (
                <ul className="list-disc pl-5">
                  {result.lesson_analytics.objective_coverage.map((row) => (
                    <li key={row.objective}>
                      {row.objective} <span className="text-muted">({row.mentioned ? "its main words were heard" : "its main words were not heard"})</span>
                    </li>
                  ))}
                </ul>
              ) : null}
              <details>
                <summary className="cursor-pointer text-muted">How each part of the class was sorted</summary>
                <ul className="mt-2 max-h-96 space-y-2 overflow-auto">
                  {(result.lesson_analytics.segments ?? [])
                    .filter((segment) => segment.text && segment.label !== "unclear")
                    .slice(0, 200)
                    .map((segment) => (
                      <li key={`${segment.start_s}-${segment.label}`} className="rounded-xl bg-canvas px-4 py-3">
                        <p className="font-medium">
                          {formatClock(segment.start_s)} · {segment.label.replace("_", " ")}
                        </p>
                        <p className="mt-1">{segment.text}</p>
                        <p className="mt-1 text-muted">{segment.evidence}</p>
                      </li>
                    ))}
                </ul>
              </details>
            </div>
          ) : null}
        </ChartCard>
      ) : null}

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
                  {profile.uncertain ? <span className="text-muted"> · check this voice</span> : ""}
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
    [...result.speakers].sort((a, b) => Number(b.role === "teacher") - Number(a.role === "teacher") || b.total_speech_s - a.total_speech_s),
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

function Card({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-2xl border border-line bg-panel p-5 shadow-sm">
      <p className="text-sm text-muted">{label}</p>
      <p className="mt-2 text-2xl font-semibold tracking-tight">{value}</p>
      {hint ? <p className="mt-1 text-xs text-muted">{hint}</p> : null}
    </div>
  );
}

function ChartCard({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="rounded-2xl border border-line bg-panel p-5 shadow-sm">
      <h2 className="mb-4 text-lg font-semibold">{title}</h2>
      {children}
    </section>
  );
}

const KINDS: [NonNullable<Question["kind"]>, string][] = [
  ["recall", "a fact, or yes or no"],
  ["understanding", "why, how, or a meaning"],
  ["application", "to solve or use an idea"],
  ["other", "class talk or unclear"],
];
const KIND_TEXT = Object.fromEntries(KINDS);

function QuestionList({
  title,
  questions,
  sessionId,
  nameOf,
  unanswered,
  note,
}: {
  title: string;
  questions: Question[];
  sessionId: string;
  nameOf: (id: string) => string;
  unanswered?: Set<string>;
  note?: string;
}) {
  const sorted = KINDS.map(([kind, text]) => [questions.filter((question) => question.kind === kind).length, text] as const).filter(([count]) => count > 0);
  return (
    <ChartCard title={title}>
      {sorted.length ? (
        <p className="mb-3 text-sm leading-6 text-muted">
          They ask for: {sorted.map(([count, text]) => `${text} (${count})`).join("; ")}. Sorted by their wording, so check them.
        </p>
      ) : null}
      {questions.length === 0 ? (
        <p className="text-sm text-muted">No questions detected for this role.</p>
      ) : (
        <ul className="space-y-3">
          {questions.map((question) => (
            <li key={question.id} className="rounded-xl bg-canvas px-4 py-3 text-sm">
              <p className="font-medium">{question.text}</p>
              <p className="mt-1 flex items-center gap-2 text-xs text-muted">
                <ClipButton sessionId={sessionId} start={question.start_s - 0.5} end={question.end_s + 8} label={`the question at ${formatClock(question.start_s)}`} />
                {formatClock(question.start_s)} · {nameOf(question.asker_speaker_id)}
                {question.kind ? ` · ${KIND_TEXT[question.kind]}` : ""}
                {unanswered?.has(question.id) ? " · no student reply detected" : ""}
              </p>
            </li>
          ))}
        </ul>
      )}
      {note ? <p className="mt-3 text-xs text-muted">{note}</p> : null}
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

function Legend({ color, label }: { color: string; label: string }) {
  return (
    <span className="inline-flex items-center gap-2">
      <span className="h-2.5 w-2.5 rounded-sm" style={{ backgroundColor: color }} />
      {label}
    </span>
  );
}

function Meta({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-muted">{label}</dt>
      <dd className="font-medium">{value}</dd>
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
