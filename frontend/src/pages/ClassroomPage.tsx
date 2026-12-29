import { FormEvent, useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { AiPanel } from "../components/AiPanel";
import { MarksTab } from "../components/MarksTab";
import { QuizEditor } from "../components/QuizEditor";
import { buttonClass, count, day, Empty, ErrorNote, inputClass, Panel, pct, quietButton, Remove, StatusTag, Table } from "../components/ui";
import { formatSeconds } from "../lib/format";
import * as learning from "../learningApi";

const TABS = ["Overview", "Students and marks", "Materials", "People"] as const;
type Tab = (typeof TABS)[number];

export function ClassroomPage() {
  const { classroomId = "" } = useParams();
  const [room, setRoom] = useState<learning.ClassroomDetail | null>(null);
  const [tab, setTab] = useState<Tab>("Overview");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setRoom(null);
    learning
      .getClassroom(classroomId)
      .then(setRoom)
      .catch((err: unknown) => setError(learning.errorText(err, "Could not load this classroom.")));
  }, [classroomId]);

  if (error) return <ErrorNote message={error} />;
  if (!room) return <Empty>Loading the classroom…</Empty>;

  return (
    <div className="space-y-6">
      <div>
        <Link to="/classrooms" className="text-sm font-medium text-accent">
          Classrooms
        </Link>
        <h1 className="mt-1 text-3xl font-semibold">{room.name}</h1>
        <p className="mt-1 text-sm text-muted">
          {room.subject || "No subject"} · {room.teacher_name || "Teacher not named"}
          {room.can_edit ? "" : " · You can view this classroom but not change it."}
        </p>
      </div>
      <div role="tablist" aria-label="Classroom sections" className="flex flex-wrap gap-2">
        {TABS.map((name) => (
          <button
            key={name}
            type="button"
            role="tab"
            aria-selected={tab === name}
            onClick={() => setTab(name)}
            className={`rounded-full px-4 py-2 text-sm font-medium ${tab === name ? "bg-accent-soft text-accent" : "text-muted hover:bg-white"}`}
          >
            {name}
          </button>
        ))}
      </div>
      {tab === "Overview" ? <Overview id={classroomId} /> : null}
      {tab === "Students and marks" ? <MarksTab id={classroomId} canEdit={room.can_edit} /> : null}
      {tab === "Materials" ? <Materials id={classroomId} canEdit={room.can_edit} /> : null}
      {tab === "People" ? <People id={classroomId} name={room.name} canEdit={room.can_edit} owner={room.owner_user_id} /> : null}
    </div>
  );
}

function useLoad<T>(load: () => Promise<T>, fallback: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const refresh = useCallback(() => {
    load()
      .then((value) => {
        setData(value);
        setError(null);
      })
      .catch((err: unknown) => setError(learning.errorText(err, fallback)));
    // The loaders are created from a stable classroom id by each caller.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fallback]);
  useEffect(refresh, [refresh]);
  return { data, error, setError, refresh };
}

function Overview({ id }: { id: string }) {
  const { data, error } = useLoad(() => learning.getClassroomInsights(id), "Could not load classroom insights.");
  if (error) return <ErrorNote message={error} />;
  if (!data) return <Empty>Loading insights…</Empty>;
  const sessions = [...data.teaching.sessions].reverse();
  return (
    <div className="space-y-6">
      <Panel title="Suggestions for the next class">
        {data.teaching.suggestions.length === 0 ? (
          <Empty>No suggestion is triggered by the current numbers. Analyse a session or add marks to see more.</Empty>
        ) : (
          <ul className="space-y-3">
            {data.teaching.suggestions.map((item) => (
              <li key={item.action} className="rounded-2xl bg-canvas p-4 text-sm leading-6">
                <p className="font-semibold">{item.action}</p>
                <p className="text-muted">{item.evidence}</p>
              </li>
            ))}
          </ul>
        )}
        <p className="mt-4 text-xs leading-5 text-muted">{data.teaching.disclaimer}</p>
      </Panel>
      <Panel title="Taught, answered, and understood">
        {data.evidence.length === 0 ? (
          <Empty>Add marks with topics to compare what was taught with what students showed they know.</Empty>
        ) : (
          <Table head={["Topic", "Teacher sentences on it", "Student turns on it", "Class average", "Result"]}>
            {data.evidence.map((row) => (
              <tr key={row.topic} className="border-t border-line">
                <td className="py-3 pr-4 font-medium">{row.topic}</td>
                <td className="pr-4">{row.taught_s ? formatSeconds(row.taught_s) : "Not heard"}</td>
                <td className="pr-4">{row.student_turns_mentioning}</td>
                <td className="pr-4">
                  {pct(row.average_pct)} <span className="text-muted">({row.students_assessed} students)</span>
                </td>
                <td>
                  <StatusTag status={row.demonstrated} />
                </td>
              </tr>
            ))}
          </Table>
        )}
        <p className="mt-4 text-xs leading-5 text-muted">
          From {data.sessions_analysed} analysed {data.sessions_analysed === 1 ? "class" : "classes"}. Hearing a topic in class is not evidence of learning. Only marks count towards the result.
          {data.sessions_unreadable ? ` ${count(data.sessions_unreadable, "report")} could not be read and ${data.sessions_unreadable === 1 ? "is" : "are"} left out.` : ""}
        </p>
      </Panel>
      <Panel title="Sessions over time">
        {sessions.length === 0 ? (
          <Empty>
            No analysed sessions in this classroom yet.{" "}
            <Link to="/start" className="font-medium text-accent">
              Start a session
            </Link>
          </Empty>
        ) : (
          <Table head={["Session", "Teacher talk", "Student talk", "Teacher questions", "Without a detected reply", "Planned concepts heard"]}>
            {sessions.map((row) => (
              <tr key={row.session_id} className="border-t border-line">
                <td className="py-3 pr-4">
                  <Link to={`/report/${row.session_id}`} className="font-medium text-accent">
                    {row.title}
                  </Link>
                  <span className="block text-xs text-muted">{day(row.created_at)}</span>
                </td>
                <td className="pr-4">{pct(row.teacher_talk_pct)}</td>
                <td className="pr-4">{pct(row.student_talk_pct)}</td>
                <td className="pr-4">{row.questions_teacher}</td>
                <td className="pr-4">{row.questions_without_reply}</td>
                <td>{pct(row.concept_coverage_pct)}</td>
              </tr>
            ))}
          </Table>
        )}
      </Panel>
    </div>
  );
}

function Materials({ id, canEdit }: { id: string; canEdit: boolean }) {
  const { data, error, setError, refresh } = useLoad(() => learning.getMaterials(id), "Could not load materials.");
  const [busy, setBusy] = useState(false);
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<learning.SearchHit[] | null>(null);
  const [quiz, setQuiz] = useState<learning.QuizDraftItem[] | null>(null);
  const navigate = useNavigate();

  const upload = async (file: File) => {
    setBusy(true);
    setError(null);
    try {
      await learning.uploadMaterial(id, file);
      refresh();
    } catch (err) {
      setError(learning.errorText(err, "Could not read that document."));
    } finally {
      setBusy(false);
    }
  };

  const search = async (event: FormEvent) => {
    event.preventDefault();
    try {
      setHits(await learning.searchMaterials(id, query.trim()));
    } catch (err) {
      setError(learning.errorText(err, "Search failed."));
    }
  };

  return (
    <div className="space-y-6">
      <ErrorNote message={error} />
      <Panel
        title="Teaching materials"
        aside={
          canEdit ? (
            <label className={`${buttonClass} cursor-pointer ${busy ? "pointer-events-none opacity-60" : ""}`}>
              {busy ? "Reading…" : "Upload a document"}
              <input
                type="file"
                accept=".pdf,.pptx,.docx,.txt,.md"
                className="sr-only"
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  event.target.value = "";
                  if (file) void upload(file);
                }}
              />
            </label>
          ) : null
        }
      >
        <p className="mb-4 text-sm leading-6 text-muted">
          PDF, PPTX, DOCX, TXT, or MD, up to 25 MB. Only the text is kept, and only people with access to this classroom can use it.
        </p>
        {!data ? <Empty>Loading materials…</Empty> : null}
        {data?.length === 0 ? <Empty>No materials yet. Upload a lesson plan, syllabus, or slides.</Empty> : null}
        <ul className="divide-y divide-line text-sm">
          {data?.map((row) => (
            <li key={row.material_id} className="flex flex-wrap items-start justify-between gap-3 py-3">
              <span className="max-w-2xl">
                <span className="font-medium">{row.title}</span>
                <span className="text-muted">
                  {" "}
                  · {row.kind} · {count(row.chunk_count, "passage")}
                </span>
                {row.outline.length ? <span className="block text-muted">Headings: {row.outline.slice(0, 6).join(", ")}</span> : null}
              </span>
              {canEdit ? (
                <Remove
                  label={`Delete ${row.title}`}
                  confirm={`Delete "${row.title}"?`}
                  onConfirm={() => {
                    learning
                      .deleteMaterial(row.material_id)
                      .then(refresh)
                      .catch((err: unknown) => setError(learning.errorText(err, "Could not delete it.")));
                  }}
                />
              ) : null}
            </li>
          ))}
        </ul>
      </Panel>
      {data?.length ? (
        <Panel title="Search the materials">
          <form className="flex gap-2" onSubmit={(event) => void search(event)}>
            <input
              aria-label="Search words"
              required
              minLength={2}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className={inputClass}
            />
            <button type="submit" className={quietButton}>
              Search
            </button>
          </form>
          {hits?.length === 0 ? <p className="mt-4 text-sm text-muted">Nothing matched those words.</p> : null}
          <ul className="mt-4 space-y-3 text-sm leading-6">
            {hits?.map((hit) => (
              <li key={`${hit.title}-${hit.locator}-${hit.text.slice(0, 30)}`} className="rounded-2xl bg-canvas p-4">
                <p className="font-medium">
                  {hit.title}, {hit.locator}
                </p>
                <p>{hit.text}</p>
              </li>
            ))}
          </ul>
        </Panel>
      ) : null}
      {quiz ? (
        <Panel title="Check the quiz before you save it">
          <p className="mb-4 text-sm leading-6 text-muted">A small AI model wrote these questions. In our tests, about one in six had a wrong or a second right answer. Read each question and mark the right answer yourself.</p>
          <QuizEditor classroomId={id} start={quiz} onSaved={(test) => navigate(`/tests/${test}`)} onCancel={() => setQuiz(null)} />
        </Panel>
      ) : null}
      <AiPanel
        title="Work with these materials"
        scope="classroom"
        scopeId={id}
        canRequest={canEdit}
        onUseQuiz={canEdit ? setQuiz : undefined}
        actions={[
          { kind: "ask_materials", label: "Answer a question", needs: "question", placeholder: "Type a topic or question, for example: equivalent fractions" },
          { kind: "quiz", label: "Draft a quiz", needs: "topic" },
          { kind: "lesson_outline", label: "Find objectives", needs: "topic" },
          { kind: "topic_gap", label: "What to revisit", needs: "topic" },
        ]}
      />
    </div>
  );
}

function People({ id, name, canEdit, owner }: { id: string; name: string; canEdit: boolean; owner?: string | null }) {
  const navigate = useNavigate();
  const { data, error, setError, refresh } = useLoad(() => learning.getMembers(id), "Could not load people.");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("reviewer");
  const add = async (event: FormEvent) => {
    event.preventDefault();
    try {
      await learning.addMember(id, email, role);
      setEmail("");
      refresh();
    } catch (err) {
      setError(learning.errorText(err, "Could not add that person."));
    }
  };
  return (
    <Panel title="People with access">
      <ErrorNote message={error} />
      {data?.members.length === 0 ? <Empty>Only administrators can open this classroom.</Empty> : null}
      <ul className="divide-y divide-line text-sm">
        {data?.members.map((member) => (
          <li key={member.user_id} className="flex items-center justify-between gap-3 py-3">
            <span>
              {member.display_name || member.email || "Account"}{" "}
              <span className="text-muted">· {member.user_id === owner ? "owner" : member.role === "reviewer" ? "can view" : "can edit"}</span>
            </span>
            {canEdit && member.user_id !== owner ? (
              <Remove
                label={`Remove ${member.email || "member"}`}
                confirm="Remove this person's access?"
                onConfirm={() => {
                  learning
                    .removeMember(id, member.user_id)
                    .then(refresh)
                    .catch((err: unknown) => setError(learning.errorText(err, "Could not remove access.")));
                }}
              />
            ) : null}
          </li>
        ))}
        {data?.invitations.map((row) => (
          <li key={row.invitation_id} className="flex items-center justify-between gap-3 py-3">
            <span>
              {row.email} <span className="text-muted">· invited, has not accepted yet</span>
            </span>
            <Remove
              label={`Cancel the invitation of ${row.email}`}
              text="Cancel"
              confirm={`Cancel the invitation of ${row.email}?`}
              onConfirm={() => {
                learning
                  .cancelInvitation(id, row.invitation_id)
                  .then(refresh)
                  .catch((err: unknown) => setError(learning.errorText(err, "Could not cancel it.")));
              }}
            />
          </li>
        ))}
      </ul>
      {canEdit ? (
        <form className="mt-4 flex flex-wrap items-end gap-3" onSubmit={(event) => void add(event)}>
          <label className="grow text-sm font-medium">
            Invite by email
            <input required type="email" value={email} onChange={(e) => setEmail(e.target.value)} className={`mt-1 ${inputClass}`} />
          </label>
          <label className="text-sm font-medium">
            Access
            <select value={role} onChange={(e) => setRole(e.target.value)} className={`mt-1 ${inputClass}`}>
              <option value="reviewer">Can view</option>
              <option value="teacher">Can edit</option>
            </select>
          </label>
          <button type="submit" className={buttonClass}>
            Invite
          </button>
          <p className="w-full text-sm leading-6 text-muted">
            InteractIQ does not send an email. Tell them to sign in or register with this address and accept the invitation.
          </p>
        </form>
      ) : null}
      {canEdit ? (
        <button
          type="button"
          className="mt-8 text-sm font-medium text-danger underline"
          onClick={() => {
            if (!window.confirm(`Delete "${name}" with its students, marks, and materials? This cannot be undone.`)) return;
            learning
              .deleteClassroom(id)
              .then(() => navigate("/classrooms"))
              .catch((err: unknown) => setError(learning.errorText(err, "Could not delete the classroom.")));
          }}
        >
          Delete this classroom
        </button>
      ) : null}
    </Panel>
  );
}
