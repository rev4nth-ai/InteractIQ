import { FormEvent, useCallback, useEffect, useState } from "react";
import { listClassrooms, type Classroom } from "../api";
import { buttonClass, count, day, Empty, ErrorNote, inputClass, Panel, pct, quietButton } from "../components/ui";
import * as learning from "../learningApi";

export function SchoolsPage() {
  const [schools, setSchools] = useState<learning.School[] | null>(null);
  const [canCreate, setCanCreate] = useState(false);
  const [selected, setSelected] = useState("");
  const [view, setView] = useState<learning.SchoolOverview | null>(null);
  const [classrooms, setClassrooms] = useState<Classroom[]>([]);
  const [name, setName] = useState("");
  const [classroom, setClassroom] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("coordinator");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    learning
      .getSchools()
      .then((body) => {
        setSchools(body.schools);
        setCanCreate(body.can_create);
        setSelected((current) => current || body.schools[0]?.school_id || "");
      })
      .catch((err: unknown) => setError(learning.errorText(err, "Could not load schools.")));
  }, []);
  useEffect(load, [load]);
  useEffect(() => {
    listClassrooms().then(setClassrooms).catch(() => setClassrooms([]));
  }, []);
  useEffect(() => {
    let current = true;
    setView(null);
    if (!selected) return;
    learning
      .getSchool(selected)
      .then((body) => {
        if (current) setView(body);
      })
      .catch((err: unknown) => {
        if (current) setError(learning.errorText(err, "Could not load this school."));
      });
    return () => {
      current = false;
    };
  }, [selected]);

  const act = (work: Promise<learning.SchoolOverview>, done?: () => void) => {
    setError(null);
    work
      .then((body) => {
        setView(body);
        done?.();
      })
      .catch((err: unknown) => setError(learning.errorText(err, "That did not work. Try again.")));
  };
  const create = async (event: FormEvent) => {
    event.preventDefault();
    try {
      const school = await learning.createSchool(name);
      setName("");
      setSelected(school.school_id);
      load();
    } catch (err) {
      setError(learning.errorText(err, "Could not create the school."));
    }
  };

  const manages = view?.school.my_role === "school_admin";
  const linked = new Set(view?.classrooms.map((row) => row.classroom_id));
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold">School overview</h1>
          <p className="mt-1 text-sm text-muted">Totals across classrooms. Transcripts and student names are not shown here.</p>
        </div>
        {schools && schools.length > 1 ? (
          <select aria-label="School" value={selected} onChange={(e) => setSelected(e.target.value)} className={`${inputClass} max-w-xs`}>
            {schools.map((school) => (
              <option key={school.school_id} value={school.school_id}>
                {school.name}
              </option>
            ))}
          </select>
        ) : null}
      </div>
      <ErrorNote message={error} />
      {!schools && !error ? <Empty>Loading schools…</Empty> : null}
      {schools?.length === 0 ? (
        <Empty>{canCreate ? "Create a school to group its classrooms." : "You have not been added to a school. Ask your InteractIQ administrator."}</Empty>
      ) : null}
      {canCreate ? (
        <form className="flex max-w-lg gap-2" onSubmit={(event) => void create(event)}>
          <input aria-label="New school name" required minLength={2} value={name} onChange={(e) => setName(e.target.value)} placeholder="New school name" className={inputClass} />
          <button type="submit" className={quietButton}>
            Create
          </button>
        </form>
      ) : null}
      {view ? (
        <>
          <Panel title={view.school.name}>
            {view.classrooms.length === 0 ? <Empty>No classrooms linked yet.</Empty> : null}
            <div className="grid gap-4 md:grid-cols-2">
              {view.classrooms.map((row) => (
                <article key={row.classroom_id} className="rounded-2xl border border-line p-5 text-sm leading-6">
                  <div className="flex items-start justify-between gap-3">
                    <h3 className="text-base font-semibold">{row.name}</h3>
                    {manages ? (
                      <button type="button" className="text-xs text-muted underline" onClick={() => act(learning.removeSchoolClassroom(selected, row.classroom_id))}>
                        Unlink
                      </button>
                    ) : null}
                  </div>
                  <p className="text-muted">
                    {row.subject || "No subject"} · {row.teacher_name || "Teacher not named"}
                  </p>
                  <p className="mt-2">
                    {count(row.sessions_analysed, "session")} analysed, last {day(row.last_session_at)}
                  </p>
                  <p>
                    {count(row.students, "student")}, {count(row.assessments, "assessment")}
                    {row.latest_assessment
                      ? row.small_group
                        ? ", results hidden because the class is very small"
                        : `, latest class result ${pct(row.latest_assessment.pct)} (${row.latest_assessment.title})`
                      : ""}
                  </p>
                  {row.topics_to_revise.length ? <p>To revise: {row.topics_to_revise.join(", ")}</p> : null}
                </article>
              ))}
            </div>
            <p className="mt-4 text-xs leading-5 text-muted">{view.note}</p>
          </Panel>
          {manages ? (
            <Panel title="Manage">
              <div className="grid gap-6 md:grid-cols-2">
                <form
                  className="space-y-3"
                  onSubmit={(event) => {
                    event.preventDefault();
                    act(learning.addSchoolClassroom(selected, classroom), () => setClassroom(""));
                  }}
                >
                  <label className="block text-sm font-medium">
                    Link one of your classrooms
                    <select required value={classroom} onChange={(e) => setClassroom(e.target.value)} className={`mt-1 ${inputClass}`}>
                      <option value="">Choose…</option>
                      {classrooms
                        .filter((row) => !linked.has(row.classroom_id))
                        .map((row) => (
                          <option key={row.classroom_id} value={row.classroom_id}>
                            {row.name}
                          </option>
                        ))}
                    </select>
                  </label>
                  <button type="submit" className={buttonClass}>
                    Link classroom
                  </button>
                </form>
                <form
                  className="space-y-3"
                  onSubmit={(event) => {
                    event.preventDefault();
                    act(learning.addSchoolMember(selected, email, role), () => setEmail(""));
                  }}
                >
                  <label className="block text-sm font-medium">
                    Invite by email
                    <input required type="email" value={email} onChange={(e) => setEmail(e.target.value)} className={`mt-1 ${inputClass}`} />
                  </label>
                  <select aria-label="School role" value={role} onChange={(e) => setRole(e.target.value)} className={inputClass}>
                    <option value="coordinator">Coordinator, can view</option>
                    <option value="school_admin">School administrator</option>
                  </select>
                  <button type="submit" className={buttonClass}>
                    Invite
                  </button>
                  <p className="text-sm leading-6 text-muted">InteractIQ does not send an email. Tell them to sign in with this address and accept.</p>
                </form>
              </div>
              <ul className="mt-6 divide-y divide-line text-sm">
                {view.members.map((member) => (
                  <li key={member.user_id} className="flex justify-between gap-3 py-3">
                    <span>
                      {member.display_name || member.email || "Account"}{" "}
                      <span className="text-muted">· {member.role === "school_admin" ? "school administrator" : "coordinator"}</span>
                    </span>
                    <button type="button" className="text-xs text-muted underline" onClick={() => act(learning.removeSchoolMember(selected, member.user_id))}>
                      Remove
                    </button>
                  </li>
                ))}
                {view.invitations.map((row) => (
                  <li key={row.invitation_id} className="flex justify-between gap-3 py-3">
                    <span>
                      {row.email} <span className="text-muted">· invited, has not accepted yet</span>
                    </span>
                    <button type="button" className="text-xs text-muted underline" onClick={() => act(learning.cancelSchoolInvitation(selected, row.invitation_id))}>
                      Cancel
                    </button>
                  </li>
                ))}
              </ul>
            </Panel>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
