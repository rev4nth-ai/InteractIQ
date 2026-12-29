import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AiPanel } from "../components/AiPanel";
import { change, count, day, Empty, ErrorNote, Panel, pct, StatusTag } from "../components/ui";
import { errorText, getClassroom, getStudent, type StudentProgress } from "../learningApi";

export function StudentPage() {
  const { studentId = "" } = useParams();
  const [data, setData] = useState<StudentProgress | null>(null);
  const [canEdit, setCanEdit] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setData(null);
    getStudent(studentId)
      .then((body) => {
        setData(body);
        return getClassroom(body.student.classroom_id).then((room) => setCanEdit(room.can_edit));
      })
      .catch((err: unknown) => setError(errorText(err, "Could not load this student.")));
  }, [studentId]);

  if (error) return <ErrorNote message={error} />;
  if (!data) return <Empty>Loading progress…</Empty>;
  const { student, progress } = data;
  return (
    <div className="space-y-6">
      <div>
        <Link to={`/classrooms/${student.classroom_id}`} className="text-sm font-medium text-accent">
          Back to the classroom
        </Link>
        <h1 className="mt-1 text-3xl font-semibold">{student.display_name}</h1>
        <p className="mt-1 text-sm text-muted">
          {progress.assessments.length ? `${pct(progress.overall_pct)} of all recorded marks` : "No marks recorded yet"}
        </p>
      </div>
      <Panel title="Topics">
        {progress.topics.length === 0 ? <Empty>Add a marksheet to see results by topic.</Empty> : null}
        <ul className="space-y-4">
          {progress.topics.map((topic) => (
            <li key={topic.topic}>
              <div className="mb-1 flex flex-wrap items-center justify-between gap-2 text-sm">
                <span className="font-medium">{topic.topic}</span>
                <span className="flex items-center gap-3">
                  <span className="text-muted">
                    {count(topic.items_marked, "item")}, {count(topic.assessments, "assessment")}
                    {topic.change_pct != null ? `, ${change(topic.change_pct)}` : ""}
                  </span>
                  <span className="font-medium tabular-nums">{pct(topic.pct)}</span>
                  <StatusTag status={topic.status} />
                </span>
              </div>
              <div className="h-2 rounded-full bg-slate-100">
                <div className="h-2 rounded-full bg-student" style={{ width: `${topic.pct ?? 0}%` }} />
              </div>
            </li>
          ))}
        </ul>
        <p className="mt-4 text-xs leading-5 text-muted">{progress.disclaimer}</p>
      </Panel>
      <Panel title="Results over time">
        {progress.assessments.length === 0 ? <Empty>No assessments yet.</Empty> : null}
        <ul className="divide-y divide-line text-sm">
          {progress.assessments.map((row) => (
            <li key={row.assessment_id} className="flex justify-between gap-4 py-3">
              <span>
                <span className="font-medium">{row.title}</span> <span className="text-muted">· {day(row.held_on)}</span>
              </span>
              <span className="tabular-nums">{pct(row.pct)}</span>
            </li>
          ))}
        </ul>
      </Panel>
      {progress.topics.length ? (
        <AiPanel
          title="Plan the next steps"
          scope="student"
          scopeId={studentId}
          canRequest={canEdit}
          actions={[
            { kind: "revision_plan", label: "Draft a revision plan" },
            { kind: "progress_narrative", label: "Draft notes for a parent meeting" },
          ]}
        />
      ) : null}
    </div>
  );
}
