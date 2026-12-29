import { ApiError, request, type Classroom } from "./api";

export type Json = Record<string, unknown>;

export interface AiStatus {
  enabled: boolean;
  ready: boolean;
  model: string | null;
  reason?: string;
}

export interface ClassroomDetail extends Classroom {
  can_edit: boolean;
  ai: AiStatus;
}

export interface TrendPoint {
  session_id: string;
  title: string;
  created_at: string;
  teacher_talk_pct: number | null;
  student_talk_pct: number | null;
  questions_teacher: number;
  questions_student: number;
  questions_without_reply: number;
  concept_coverage_pct: number | null;
}

export type TopicStatus = "strong" | "developing" | "needs_support" | "revise" | "secure" | "not_enough_evidence";

export interface ClassTopic {
  topic: string;
  average_pct: number;
  students_assessed: number;
  students_below_support: number;
  items: number;
  status: TopicStatus;
}

export interface EvidenceRow {
  topic: string;
  taught_s: number;
  sessions_mentioning: number;
  student_turns_mentioning: number;
  average_pct: number;
  students_assessed: number;
  demonstrated: TopicStatus;
}

export interface ClassroomInsights {
  teaching: { sessions: TrendPoint[]; suggestions: Array<{ action: string; evidence: string }>; disclaimer: string };
  learning: { students: number; students_with_marks: number; topics: ClassTopic[] };
  evidence: EvidenceRow[];
  sessions_analysed: number;
  sessions_unreadable: number;
}

export interface StudentRow {
  student_id: string;
  classroom_id: string;
  display_name: string;
  external_ref: string | null;
  overall_pct: number | null;
  change_pct: number | null;
  needs_support: string[];
  assessments: number;
}

export interface StudentTopic {
  topic: string;
  pct: number | null;
  items_marked: number;
  assessments: number;
  status: TopicStatus;
  change_pct: number | null;
}

export interface StudentProgress {
  student: StudentRow;
  progress: {
    assessments: Array<{ assessment_id: string; title: string; held_on: string; pct: number | null; items_marked: number }>;
    overall_pct: number | null;
    topics: StudentTopic[];
    disclaimer: string;
  };
}

export interface SimilarStudent {
  row: number;
  display_name: string;
  similar_to: { student_id: string; display_name: string };
}
/** The teacher's answer to "is this the same student?": a student id, or null for a new student. */
export type SameAs = Record<string, string | null>;

export interface MarksCheck {
  errors: string[];
  warnings: string[];
  items: Array<{ topic: string; max_marks: number; similar_to: string | null }>;
  students: number;
  new_students: string[];
  similar: SimilarStudent[];
  marks: number;
  duplicate: {
    title: string;
    held_on: string;
    can_replace: boolean;
    changes: Array<{ student: string; topic: string; old_marks: number; new_marks: number }>;
  } | null;
}

export interface TestItem {
  item_id: string;
  topic: string;
  prompt: string | null;
  max_marks: number;
  options?: string[];
  correct_index?: number;
}

export interface TestDetail {
  assessment_id: string;
  classroom_id: string;
  title: string;
  kind: string;
  held_on: string;
  items: TestItem[];
  students: Array<{ student_id: string; display_name: string; external_ref: string | null; marks: Record<string, { marks: number; answer: string | null }> }>;
  history: Array<{ id: number; display_name: string | null; item_id: string; old_marks: number | null; new_marks: number | null; reason: string; changed_by_email: string | null; changed_at: string }>;
  analysis: Array<{
    item_id: string;
    topic: string;
    answered: number;
    average_pct: number | null;
    choices: number[] | null;
    common_wrong: { option: number; text: string; count: number; of: number } | null;
  }>;
}

export interface QuizDraftItem {
  topic: string;
  prompt: string;
  options: string[];
  /** -1 until a person has marked the right answer. */
  correct_index: number;
  /** What the AI model thinks is right. Shown, never saved. */
  suggested_index?: number;
}

export interface Assessment {
  assessment_id: string;
  title: string;
  kind: string;
  held_on: string;
  students_marked: number;
  items: Array<{ item_id: string; topic: string; max_marks: number }>;
}

export interface Material {
  material_id: string;
  title: string;
  kind: string;
  chunk_count: number;
  outline: string[];
  semantic_search: boolean;
}

export interface SearchHit {
  title: string;
  locator: string;
  text: string;
}

export interface Member {
  user_id: string;
  role: string;
  email?: string | null;
  display_name?: string | null;
}

export type InsightScope = "session" | "classroom" | "student";

export interface InsightPayload {
  summary?: string;
  key_points?: Array<{ text: string; source_ids: string[] }>;
  points?: Array<{ text?: string; action?: string; reason?: string; idea?: string | null; source_ids?: string[] }>;
  steps?: Array<{ topic: string; activity: string; source_ids: string[] }>;
  questions?: Array<{ question: string; options: string[]; answer_index: number; topic: string; source_ids: string[] }>;
  objectives?: Array<{ text: string; source_ids: string[] }>;
  concepts?: string[];
  found_in_sources?: boolean;
  disclaimer: string;
  note?: string | null;
  removed_unsupported: number;
}

export interface Insight {
  insight_id: string;
  kind: string;
  status: "queued" | "running" | "completed" | "failed";
  model: string | null;
  error: string | null;
  latency_s: number | null;
  created_at: string;
  request: { question?: string; topic?: string };
  payload: InsightPayload | null;
  sources: Array<{ id: string; label: string; text: string; cited?: boolean }>;
}

export interface PendingInvitation {
  invitation_id: string;
  email: string;
  role: string;
}

export interface School {
  school_id: string;
  name: string;
  my_role: string;
}

export interface SchoolOverview {
  school: School;
  classrooms: Array<{
    classroom_id: string;
    name: string;
    subject: string | null;
    teacher_name: string | null;
    sessions_analysed: number;
    last_session_at: string | null;
    students: number;
    assessments: number;
    latest_assessment: { title: string; held_on: string; pct: number | null } | null;
    topics_to_revise: string[];
    small_group: boolean;
  }>;
  members: Member[];
  invitations: PendingInvitation[];
  note: string;
}

const post = <T>(path: string, body: unknown) =>
  request<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
const remove = <T>(path: string) => request<T>(path, { method: "DELETE" });

export const errorText = (err: unknown, fallback: string) => (err instanceof ApiError ? err.message : fallback);

export const getClassroom = (id: string) => request<ClassroomDetail>(`/api/classrooms/${id}`);
export const deleteClassroom = (id: string) => remove(`/api/classrooms/${id}`);
export const getClassroomInsights = (id: string) => request<ClassroomInsights>(`/api/classrooms/${id}/insights`);
export const getStudents = (id: string) => request<{ students: StudentRow[] }>(`/api/classrooms/${id}/students`).then((b) => b.students);
export const addStudent = (id: string, display_name: string) => post<StudentRow>(`/api/classrooms/${id}/students`, { display_name });
export const deleteStudent = (id: string) => remove(`/api/students/${id}`);
export const getStudent = (id: string) => request<StudentProgress>(`/api/students/${id}`);
export const getAssessments = (id: string) =>
  request<{ assessments: Assessment[] }>(`/api/classrooms/${id}/assessments`).then((b) => b.assessments);
export interface MarksUpload {
  title: string;
  kind: string;
  held_on: string;
  csv_text: string;
  same_as?: SameAs;
  on_duplicate?: "refuse" | "replace" | "add";
  reason?: string;
}
export const checkMarks = (id: string, body: MarksUpload) => post<MarksCheck>(`/api/classrooms/${id}/assessments/check`, body);
export const addMarksheet = (id: string, body: MarksUpload) =>
  post<{ students_added: number; marks_saved: number; marks_changed: number }>(`/api/classrooms/${id}/assessments`, body);
export const importStudents = (id: string, text: string, same_as: SameAs = {}) =>
  post<{ saved: boolean; added: number; already_there: number; similar: SimilarStudent[] }>(`/api/classrooms/${id}/students/import`, { text, same_as });
export const editStudent = (id: string, display_name: string, external_ref: string | null) => post<StudentRow>(`/api/students/${id}`, { display_name, external_ref });
export const mergeStudent = (id: string, into_student_id: string) => post<{ marks_moved: number }>(`/api/students/${id}/merge`, { into_student_id });
export const getTest = (id: string) => request<TestDetail>(`/api/assessments/${id}`);
export const changeMarks = (id: string, changes: Array<{ student_id: string; item_id: string; marks: number | null }>, reason: string) =>
  post<{ marks_added: number; marks_changed: number }>(`/api/assessments/${id}/marks`, { changes, reason });
export const addQuiz = (id: string, body: { title: string; held_on: string; items: QuizDraftItem[] }) =>
  post<{ assessment_id: string }>(`/api/classrooms/${id}/quizzes`, body);
export const addAnswers = (id: string, csv_text: string, same_as: SameAs = {}) =>
  post<{ saved: boolean; similar: SimilarStudent[]; marks_added: number; marks_changed: number; students_added: number }>(`/api/assessments/${id}/responses`, { csv_text, same_as });
export const deleteAssessment = (id: string) => remove(`/api/assessments/${id}`);
export const getMaterials = (id: string) => request<{ materials: Material[] }>(`/api/classrooms/${id}/materials`).then((b) => b.materials);
export const uploadMaterial = (id: string, file: File) => {
  const form = new FormData();
  form.append("file", file);
  return request<Material>(`/api/classrooms/${id}/materials`, { method: "POST", body: form });
};
export const deleteMaterial = (id: string) => remove(`/api/materials/${id}`);
export const searchMaterials = (id: string, q: string) =>
  request<{ results: SearchHit[] }>(`/api/classrooms/${id}/materials/search?q=${encodeURIComponent(q)}`).then((b) => b.results);
export interface People {
  members: Member[];
  invitations: PendingInvitation[];
}
export const getMembers = (id: string) => request<People>(`/api/classrooms/${id}/members`);
export const addMember = (id: string, email: string, role: string) => post<People>(`/api/classrooms/${id}/members`, { email, role });
export const removeMember = (id: string, user: string) => remove<People>(`/api/classrooms/${id}/members/${user}`);
export const cancelInvitation = (id: string, invitation: string) => remove<People>(`/api/classrooms/${id}/invitations/${invitation}`);
export interface Invitation {
  invitation_id: string;
  email: string;
  role: string;
  scope_type: "classroom" | "school";
  scope_id: string;
  place: string;
  invited_by_name: string | null;
  invited_by_email: string | null;
}
export const myInvitations = () => request<{ invitations: Invitation[] }>("/api/invitations").then((b) => b.invitations);
export const answerInvitation = (id: string, accept: boolean) => post(`/api/invitations/${id}/${accept ? "accept" : "decline"}`, {});
export const getAiStatus = () => request<AiStatus>("/api/ai/status");
export const listInsights = (scope: InsightScope, id: string) =>
  request<{ insights: Insight[] }>(`/api/ai/insights?scope_type=${scope}&scope_id=${id}`).then((b) => b.insights);
export const requestInsight = (body: { kind: string; scope_type: InsightScope; scope_id: string; question?: string; topic?: string; count?: number }) =>
  post<Insight>("/api/ai/insights", body);
export const deleteInsight = (id: string) => remove(`/api/ai/insights/${id}`);
export const getSchools = () => request<{ schools: School[]; can_create: boolean }>("/api/schools");
export const createSchool = (name: string) => post<School>("/api/schools", { name });
export const getSchool = (id: string) => request<SchoolOverview>(`/api/schools/${id}`);
export const addSchoolClassroom = (id: string, classroom_id: string) => post<SchoolOverview>(`/api/schools/${id}/classrooms`, { classroom_id });
export const removeSchoolClassroom = (id: string, classroom: string) => remove<SchoolOverview>(`/api/schools/${id}/classrooms/${classroom}`);
export const addSchoolMember = (id: string, email: string, role: string) => post<SchoolOverview>(`/api/schools/${id}/members`, { email, role });
export const cancelSchoolInvitation = (id: string, invitation: string) => remove<SchoolOverview>(`/api/schools/${id}/invitations/${invitation}`);
export const removeSchoolMember = (id: string, user: string) => remove<SchoolOverview>(`/api/schools/${id}/members/${user}`);
