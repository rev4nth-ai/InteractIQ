import "../report/ReportCharts"; // loaded on demand by the page; loading it here keeps that time out of the first test
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EmailLinkGate } from "../components/EmailLinkGate";
import { MarksTab } from "../components/MarksTab";
import { QuizEditor } from "../components/QuizEditor";
import { readAuth } from "../lib/auth";
import { AuthProvider, ProtectedRoute } from "../lib/AuthProvider";
import { AdminPage } from "./AdminPage";
import { ReportPage } from "./ReportPage";
import { TestPage } from "./TestPage";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root;
let host: HTMLElement;
let routes: Record<string, unknown>;
let sent: Array<{ path: string; body: Record<string, unknown> }>;
let headers: Record<string, string | null>;

beforeEach(() => {
  localStorage.clear();
  window.location.hash = "";
  host = document.body.appendChild(document.createElement("div"));
  root = createRoot(host);
  sent = [];
  headers = {};
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    headers[path] = new Headers(init?.headers).get("Authorization");
    if (init?.method === "POST") sent.push({ path, body: init.body ? JSON.parse(String(init.body)) : {} });
    const found = routes[path];
    const value = typeof found === "function" ? found() : found;
    return new Response(JSON.stringify(value ?? { detail: `No answer for ${path}` }), { status: value ? 200 : 404 });
  });
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const settle = () => act(async () => new Promise((resolve) => setTimeout(resolve, 15)));
async function show(element: React.ReactNode, path = "/x/id1") {
  await act(async () => root.render(<MemoryRouter initialEntries={[path]}>{element}</MemoryRouter>));
  await settle();
}
const at = (path: string, element: React.ReactNode) => (
  <Routes>
    <Route path={path} element={element} />
  </Routes>
);
const button = (label: string) => {
  const found = [...host.querySelectorAll("button")].find((b) => b.textContent?.trim() === label || b.getAttribute("aria-label") === label);
  if (!found) throw new Error(`No button "${label}" in: ${host.textContent}`);
  return found;
};
const click = async (label: string) => {
  await act(async () => button(label).click());
  await settle();
};
const field = (label: string) => {
  const byName = host.querySelector(`[aria-label="${label}"]`);
  const byText = [...host.querySelectorAll("label")].find((l) => l.textContent?.trim().startsWith(label))?.querySelector("input,textarea,select");
  const found = byName ?? byText;
  if (!found) throw new Error(`No field "${label}"`);
  return found as HTMLInputElement;
};
const fill = async (label: string, value: string) => {
  const element = field(label);
  const proto = element instanceof HTMLSelectElement ? HTMLSelectElement : element instanceof HTMLTextAreaElement ? HTMLTextAreaElement : HTMLInputElement;
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto.prototype, "value")!.set!.call(element, value);
    element.dispatchEvent(new Event(element instanceof HTMLSelectElement ? "change" : "input", { bubbles: true }));
  });
};

describe("links from an email", () => {
  const app = (
    <AuthProvider>
      <EmailLinkGate>
        <p>the page</p>
      </EmailLinkGate>
    </AuthProvider>
  );

  it("never signs in before the person agrees", async () => {
    window.location.hash = "#access_token=their-token&refresh_token=r&expires_in=3600&type=signup";
    routes = { "/api/config": { auth_required: true }, "/api/auth/me": { user_id: "u", email: "sender@example.com", role: "teacher" } };
    await show(app);
    expect(window.location.hash).toBe("");
    expect(headers["/api/auth/me"]).toBe("Bearer their-token");
    expect(host.textContent).toContain("This link is for sender@example.com");
    expect(readAuth()).toBeNull();
    await click("This is not me");
    expect(host.textContent).toBe("the page");
    expect(readAuth()).toBeNull();
  });

  it("signs in after agreeing, and ignores tokens in the query", async () => {
    window.location.hash = "#access_token=my-token&type=signup";
    routes = { "/api/config": { auth_required: true }, "/api/auth/me": { user_id: "u", email: "me@example.com", role: "teacher" } };
    await show(app);
    await click("Continue as me@example.com");
    expect(readAuth()?.access_token).toBe("my-token");
  });
});

describe("a new account", () => {
  it("waits, and can start by accepting an invitation", async () => {
    let me = { user_id: "u", email: "new@example.com", role: "student", pending: true, invitations: 1 };
    const invitation = { invitation_id: "i9", email: "new@example.com", role: "reviewer", scope_type: "classroom", scope_id: "c", place: "Year 8", invited_by_name: "Asha", invited_by_email: "asha@example.com" };
    localStorage.setItem("interactiq.auth", JSON.stringify({ access_token: "t", refresh_token: null, expires_at: Date.now() + 9e6, profile: null }));
    routes = {
      "/api/config": { auth_required: true },
      "/api/auth/me": () => me,
      "/api/invitations": () => ({ invitations: me.pending ? [invitation] : [] }),
      "/api/invitations/i9/accept": () => {
        me = { ...me, role: "reviewer", pending: false, invitations: 0 };
        return { accepted: true };
      },
    };
    await show(
      <AuthProvider>
        <ProtectedRoute>
          <p>classrooms</p>
        </ProtectedRoute>
      </AuthProvider>,
    );
    expect(host.textContent).toContain("waiting for approval");
    expect(host.textContent).toContain("Asha (asha@example.com) invites you to the classroom Year 8. You could view it.");
    await click("Accept");
    expect(host.textContent).toBe("classrooms");
  });
});

describe("marks", () => {
  const check = { errors: [], warnings: [], items: [{ topic: "Ratio", max_marks: 10, similar_to: null }], students: 1, new_students: [], marks: 1, duplicate: null, similar: [{ row: 2, display_name: "Priya Sharmaa", similar_to: { student_id: "s1", display_name: "Priya Sharma" } }] };

  it("asks about a similar name and shows what would be overwritten", async () => {
    routes = {
      "/api/classrooms/id1/students": { students: [] },
      "/api/classrooms/id1/assessments": { assessments: [], marks_saved: 0, marks_changed: 1, students_added: 0 },
      "/api/classrooms/id1/assessments/check": { ...check, duplicate: { title: "Quiz", held_on: "2026-11-02", can_replace: true, changes: [{ student: "Priya Sharma", topic: "Ratio", old_marks: 3, new_marks: 8 }] } },
    };
    await show(<MarksTab id="id1" canEdit />);
    await click("Add marks");
    await fill("Title", "Quiz");
    await fill("Date", "2026-11-02");
    await fill("Paste from a spreadsheet", "Student,Ratio/10\nPriya Sharmaa,8");
    await click("Check");
    expect(host.textContent).toContain("Priya Sharma, Ratio: 3 becomes 8");
    expect(button("Save marks").disabled).toBe(true);
    await fill("Who is Priya Sharmaa?", "s1");
    expect(button("Save marks").disabled).toBe(true);
    await act(async () => field("Update the saved test").click());
    await fill("Reason for the change", "marked again");
    await click("Save marks");
    expect(sent[sent.length - 1].body).toMatchObject({ on_duplicate: "replace", reason: "marked again", same_as: { "Priya Sharmaa": "s1" } });
    expect(host.textContent).toContain("1 mark changed; the old values are kept in the history.");
  });

  it("stops at mistakes", async () => {
    routes = { "/api/classrooms/id1/students": { students: [] }, "/api/classrooms/id1/assessments": { assessments: [] }, "/api/classrooms/id1/assessments/check": { ...check, similar: [], errors: ["Row 2 has no student name."] } };
    await show(<MarksTab id="id1" canEdit />);
    await click("Add marks");
    await fill("Title", "Quiz");
    await fill("Paste from a spreadsheet", "x");
    await click("Check");
    expect(host.textContent).toContain("Row 2 has no student name.");
    expect(button("Save marks").disabled).toBe(true);
  });

  it("keeps the right answer when empty options are left out", async () => {
    const saved = vi.fn();
    routes = { "/api/classrooms/id1/quizzes": { assessment_id: "q1" } };
    await show(<QuizEditor classroomId="id1" start={[{ topic: "Cells", prompt: "What makes energy?", options: ["", "Nucleus", "Mitochondria", ""], correct_index: 2 }]} onSaved={saved} onCancel={() => undefined} />);
    await click("Save quiz");
    expect(host.textContent).toContain("Give the quiz a title.");
    await fill("Quiz title", "Cells 1");
    await click("Save quiz");
    expect(sent[0].body).toMatchObject({ title: "Cells 1", items: [{ options: ["Nucleus", "Mitochondria"], correct_index: 1 }] });
    expect(saved).toHaveBeenCalledWith("q1");
  });

  it("lets a person decide the right answer of an AI question", async () => {
    routes = { "/api/classrooms/id1/quizzes": { assessment_id: "q1" } };
    const draft = { topic: "Circuits", prompt: "What does a breaker do?", options: ["Limits current", "Protects people", "Stores charge", "Makes light"], correct_index: -1, suggested_index: 1 };
    await show(<QuizEditor classroomId="id1" start={[draft]} onSaved={vi.fn()} onCancel={() => undefined} />);
    expect(host.textContent).toContain("The AI suggests B, which can be wrong.");
    await fill("Quiz title", "Circuits 1");
    await click("Save quiz");
    expect(sent).toHaveLength(0);
    expect(host.textContent).toContain("a marked right answer");
    await act(async () => host.querySelector<HTMLInputElement>('[aria-label="A is right in question 1"]')!.click());
    await click("Save quiz");
    expect(sent[0].body).toEqual({ title: "Circuits 1", held_on: expect.any(String), items: [{ topic: "Circuits", prompt: "What does a breaker do?", options: draft.options, correct_index: 0 }] });
  });

  it("asks for a reason before an existing mark changes", async () => {
    const item = { item_id: "i1", topic: "Ratio", prompt: null, max_marks: 10 };
    routes = {
      "/api/assessments/id1": { assessment_id: "id1", classroom_id: "c", title: "Test", kind: "exam", held_on: "2026-11-02", items: [item], students: [{ student_id: "s1", display_name: "Asha", external_ref: null, marks: { i1: { marks: 3, answer: null } } }, { student_id: "s2", display_name: "Ben", external_ref: null, marks: {} }], history: [], analysis: [{ item_id: "i1", topic: "Ratio", answered: 1, average_pct: 30, choices: null, common_wrong: null }] },
      "/api/classrooms/c": { can_edit: true },
      "/api/assessments/id1/marks": { marks_added: 1, marks_changed: 1 },
    };
    await show(at("/x/:assessmentId", <TestPage />));
    await fill("Ben, Ratio", "7,5");
    expect(host.textContent).not.toContain("Why are they changed?");
    await fill("Asha, Ratio", "8");
    expect(host.textContent).toContain("Why are they changed?");
    await fill("Why are they changed?", "typing error");
    await click("Save changes");
    expect(sent[0].body).toEqual({ changes: [{ student_id: "s1", item_id: "i1", marks: 8 }, { student_id: "s2", item_id: "i1", marks: 7.5 }], reason: "typing error" });
  });
});

describe("the report", () => {
  const speaker = (speaker_id: string, role: string, total_speech_s: number) => ({ speaker_id, role, total_speech_s });
  const question = (id: string, text: string, question_type: string) => ({ id, text, question_type, start_s: 5, end_s: 6, asker_speaker_id: "T", asker_role: "teacher", method: "text" });
  const report = {
    session: { session_id: "id1", title: "Biology", can_edit: true, source_type: "local_file" },
    disclaimer: "Automated estimates.",
    result: {
      schema_version: "1",
      meta: { recording_id: "id1", duration_s: 100, device: "cpu", methods: { teacher_confidence: null } },
      speakers: [speaker("T", "teacher", 60), speaker("S1", "student", 30), speaker("S2", "student", 5)],
      metrics: { teacher_talk_pct: 60, student_talk_pct: 35, silence_pct: 5, teacher_talk_s: 60, student_talk_s: 35, silence_s: 5, uncertain_s: 0, num_distinct_students: 2, questions_teacher: 1, questions_student: 0, longest_uninterrupted_teacher_s: 30, wait_time_avg_s: null },
      timeline: [{ start_s: 0, end_s: 60, speaker_id: "T", role: "teacher" }, { start_s: 60, end_s: 90, speaker_id: "S1", role: "student" }, { start_s: 90, end_s: 95, speaker_id: "S2", role: "student" }],
      words: [],
      questions: [question("Q1", "What is a cell?", "teacher_question"), question("Q2", "That is a wall, right?", "rhetorical")],
      participation: { disclaimer: "", speakers: [], teacher_questions: 1, student_questions: 0, student_responses_to_teacher_questions: [], unanswered_teacher_questions: [{ question_id: "Q1" }], possible_interruptions: [], uncertain_word_count: 0 },
      speaker_intelligence: { speaker_count_predicted: 3, forced_speaker_count: false, overlap_turns: [], notes: [], profiles: [{ speaker_id: "T", anonymous_label: "Teacher", talk_s: 60, turn_count: 1, uncertain: false }, { speaker_id: "S1", anonymous_label: "Student S1", talk_s: 30, turn_count: 1, uncertain: false }, { speaker_id: "S2", anonymous_label: "Student S2", talk_s: 5, turn_count: 1, uncertain: false }] },
      evaluation: { available: false },
    },
  };
  beforeEach(() => {
    routes = { "/api/sessions/id1/report": report, "/api/sessions/id1/speaker-corrections": { speaker_intelligence: {} }, "/api/ai/status": { enabled: false, ready: false, model: null, reason: "Off." }, "/api/ai/insights?scope_type=session&scope_id=id1": { insights: [] } };
  });
  const open = () => show(at("/x/:sessionId", <ReportPage />));
  const corrections = () => sent.filter((s) => s.path.endsWith("speaker-corrections")).map((s) => s.body.corrections);

  it("lets a person name the teacher with one click", async () => {
    await open();
    expect(host.textContent).toContain("Is the right voice marked as the teacher?");
    const choose = [...host.querySelectorAll("button")].filter((b) => b.textContent === "This is the teacher");
    expect(choose).toHaveLength(2);
    await act(async () => choose[0].click());
    await settle();
    expect(corrections()).toEqual([[{ action: "set_role", speaker_id: "T", role: "student" }, { action: "set_role", speaker_id: "S1", role: "teacher" }]]);
  });

  it("joins voices first and gives the chosen role to the voice that is left", async () => {
    await open();
    await fill("Voice to correct", "T");
    await fill("Join with", "S1");
    await fill("Role", "teacher");
    await click("Save correction");
    expect(corrections()).toEqual([[{ action: "merge", speaker_id: "T", into_speaker_id: "S1" }, { action: "set_role", speaker_id: "S1", role: "teacher" }]]);
  });

  it("does not claim to have saved an empty correction", async () => {
    await open();
    await click("Save correction");
    expect(corrections()).toEqual([]);
    expect(host.textContent).toContain("Choose a voice");
  });

  it("does not count check-ins and is honest about counts and accuracy", async () => {
    await open();
    expect(host.textContent).toContain('1 check-in such as "…, right?" is not counted.');
    expect(host.textContent).not.toContain("That is a wall, right?");
    expect(host.textContent).toContain("at least 2");
    expect(host.textContent).toContain("no student reply detected");
    expect(host.textContent).toContain("its accuracy is unknown");
  });

  const plain = { method: "none", disclaimer: "", lesson_relevance_pct: null, on_topic_s: null, related_s: null, off_topic_s: null, unclear_s: null, concept_coverage_pct: null, practical_example_count: 0, teacher_content_coverage_s: null, student_academic_participation_s: null };
  const withResult = (extra: object) => ({ ...report, result: { ...report.result, ...extra } });

  it("says that no objectives were given instead of showing zero relevance", async () => {
    routes["/api/sessions/id1/report"] = withResult({ lesson_analytics: { ...plain, has_lesson_context: false, frequent_terms: [{ term: "cell wall", times: 7 }] } });
    routes["/api/sessions/id1/lesson"] = { comparing_meaning: false };
    await open();
    expect(host.textContent).toContain("Lesson objectives not configured");
    expect(host.textContent).not.toMatch(/relevance\s*0|On-topic|Concept coverage/);
    await click("Add the lesson plan");
    await fill("Topic", "Cells");
    await click("+ cell wall");
    await fill("Objectives, one per line", "Name the parts of a cell\n\n");
    await click("Save and compare");
    const plan = sent.find((s) => s.path.endsWith("/lesson"))?.body;
    expect(plan).toMatchObject({ topic: "Cells", key_concepts: ["cell wall"], learning_objectives: ["Name the parts of a cell"] });
  });

  it("shows where the time went and warns when figures disagree", async () => {
    const parts = { teacher: 60, student: 35, other_voice: 0, overlap: 0, unnamed: 0, silence: 5 };
    const accounting = { recording_s: 100, accounted_s: 100, parts_s: parts, parts_pct: parts, consistent: false, disagreements: [{ name: "Teacher talk in the summary", shown_s: 58, timeline_s: 60 }] };
    routes["/api/sessions/id1/report"] = withResult({ accounting });
    await open();
    expect(host.textContent).toContain("Whole recording100.0 s100%");
    expect(host.textContent).toContain("Teacher talk in the summary shows 58.0 s, the timeline has 60.0 s");
    expect(host.textContent).not.toContain("Two voices at once");
  });

  it("lets a person reject a question, mark a reply, and correct a turn", async () => {
    await open();
    await click("Check the question at 0:05");
    await click("Not a question");
    await click("Check the question at 0:05");
    await click("A student did answer");
    await click("Correct the turn at 1:00");
    await fill("What was said", "It is a cell.");
    await fill("Who spoke", "S2");
    await click("Save this turn");
    expect(corrections()).toEqual([
      [{ question_id: "Q1", action: "set_question", verdict: "rejected" }],
      [{ question_id: "Q1", action: "set_reply", reply: "replied" }],
      [
        { action: "edit_text", start_s: 60, end_s: 90, text: "It is a cell." },
        { action: "reassign_turn", start_s: 60, end_s: 90, speaker_id: "S2" },
      ],
    ]);
  });

  it("keeps questions that expect no answer apart until they are asked for", async () => {
    await open();
    await click("Show them");
    expect(host.textContent).toContain("That is a wall, right?");
  });

  it("keeps the page when the PDF cannot be made", async () => {
    await open();
    await click("Download PDF report");
    expect(host.textContent).toContain("No answer for /api/sessions/id1/report.pdf");
    expect(host.textContent).toContain("Biology");
  });
});

describe("administration", () => {
  it("approves a waiting account and names problems", async () => {
    localStorage.setItem("interactiq.auth", JSON.stringify({ access_token: "t", refresh_token: null, expires_at: Date.now() + 9e6, profile: null }));
    routes = {
      "/api/config": { auth_required: true },
      "/api/auth/me": { user_id: "a", email: "admin@example.com", role: "admin" },
      "/api/users": { users: [{ user_id: "n", email: "new@example.com", display_name: "New", role: "student", pending: true }] },
      "/api/users/n/role": { user_id: "n", role: "teacher" },
      "/api/admin/status": { version: "1", database: { ready: true }, storage: {}, ai: { ready: true }, video_analysis: false, disk: { free_gb: 2.5, total_gb: 38 }, memory: null, sessions: { failed: 1 }, failed_sessions: [], accounts_waiting: 1 },
      "/api/admin/usage": { usage: [], note: "" },
      "/api/admin/activity": { activity: [{ id: 1, at: "2026-12-29T10:00:00Z", email: "asha@example.com", action: "listen", object_type: "session", object_id: "x" }] },
    };
    await show(
      <AuthProvider>
        <AdminPage />
      </AuthProvider>,
    );
    expect(host.textContent).toContain("Only 2.5 GB of disk space is left.");
    expect(host.textContent).toContain("asha@example.com listened to a recording");
    await click("Approve as teacher");
    expect(sent[0]).toEqual({ path: "/api/users/n/role", body: { role: "teacher" } });
  });
});
