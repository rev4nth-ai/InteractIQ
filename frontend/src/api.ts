import type { GroundTruthDoc, ReportPayload, Session } from "./types";
import { accessToken, readAuth, writeAuth, type AuthProfile, type AuthSession } from "./lib/auth";

const API = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function parseError(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: string };
    if (typeof body.detail === "string") return body.detail;
  } catch {
    /* ignore */
  }
  return `Request failed (${response.status})`;
}

async function refreshIfNeeded(): Promise<void> {
  const session = readAuth();
  if (!session?.refresh_token || !session.expires_at) return;
  if (Date.now() < session.expires_at - 30_000) return;
  const response = await fetch(`${API}/api/auth/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: session.refresh_token }),
  });
  if (!response.ok) {
    writeAuth(null);
    throw new ApiError(401, "Your session expired. Sign in again.");
  }
  const body = (await response.json()) as {
    access_token?: string;
    refresh_token?: string;
    expires_in?: number;
    profile?: AuthSession["profile"];
  };
  writeAuth({
    access_token: body.access_token ?? null,
    refresh_token: body.refresh_token ?? session.refresh_token,
    expires_at: Date.now() + Number(body.expires_in || 3600) * 1000,
    profile: body.profile ?? session.profile,
  });
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  if (!path.startsWith("/api/auth/")) {
    try {
      await refreshIfNeeded();
    } catch (err) {
      if (err instanceof ApiError) throw err;
    }
  }
  const headers = new Headers(init?.headers);
  const token = accessToken();
  if (token && !headers.has("Authorization")) headers.set("Authorization", `Bearer ${token}`);
  let response: Response;
  try {
    response = await fetch(`${API}${path}`, { ...init, headers });
  } catch {
    throw new ApiError(0, "InteractIQ backend is unavailable. Start the API and try again.");
  }
  if (response.status === 401 && !path.startsWith("/api/auth/")) {
    writeAuth(null);
  }
  if (!response.ok) {
    throw new ApiError(response.status, await parseError(response));
  }
  return (await response.json()) as T;
}

export interface PublicConfig {
  public_base_url: string | null;
  google_client_id: string | null;
  google_drive_configured: boolean;
  youtube_download: boolean;
  drive_scope: string;
  auth_required?: boolean;
  video_analysis?: boolean;
}

export interface YoutubeInspect {
  provider: string;
  video_id: string;
  canonical_url: string;
  accessible: boolean;
  title: string | null;
  author: string | null;
  download_permitted: boolean;
  capture_required: boolean;
  message: string;
}

export interface DriveInspect {
  provider: string;
  file_id: string;
  canonical_url: string;
  authorization_required: boolean;
  public_download_assumed: boolean;
  google_drive_configured: boolean;
  message: string;
}

export async function health(): Promise<{ status: string; auth_required: boolean }> {
  return request("/api/health");
}

export async function signup(email: string, password: string, displayName?: string) {
  return request<{
    access_token?: string | null;
    refresh_token?: string | null;
    expires_in?: number;
    email_confirmation_required?: boolean;
    profile?: { user_id: string; email?: string; role?: string; display_name?: string };
  }>("/api/auth/signup", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password, display_name: displayName }),
  });
}

export async function login(email: string, password: string) {
  return request<{
    access_token?: string | null;
    refresh_token?: string | null;
    expires_in?: number;
    profile?: { user_id: string; email?: string; role?: string; display_name?: string };
  }>("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
}

export async function updatePassword(password: string) {
  return request<{ updated: boolean }>("/api/auth/update-password", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ password }),
  });
}

export async function recoverPassword(email: string) {
  return request<{ sent: boolean; message: string }>("/api/auth/recover", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email }),
  });
}

export async function logout() {
  try {
    await request("/api/auth/logout", { method: "POST" });
  } finally {
    writeAuth(null);
  }
}

export async function getProfile() {
  return request<AuthProfile>("/api/auth/me");
}

/** Whose account a token belongs to, without signing this browser in. */
export async function getProfileFor(token: string) {
  return request<AuthProfile>("/api/auth/me", { headers: { Authorization: `Bearer ${token}` } });
}

/** Up to one minute of a class recording, fetched with the login and kept only in this page. */
export async function getClip(sessionId: string, start: number, end: number): Promise<ArrayBuffer> {
  await refreshIfNeeded();
  const token = accessToken();
  const response = await fetch(`${API}/api/sessions/${sessionId}/audio?start_s=${start.toFixed(2)}&end_s=${end.toFixed(2)}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!response.ok) throw new ApiError(response.status, await parseError(response));
  return response.arrayBuffer();
}

export async function reanalyse(sessionId: string): Promise<Session> {
  return request(`/api/sessions/${sessionId}/reanalyse`, { method: "POST" });
}

export function reportPdfUrl(sessionId: string): string {
  return `${API}/api/sessions/${sessionId}/report.pdf`;
}

export async function downloadFile(path: string, filename: string): Promise<void> {
  await refreshIfNeeded();
  const headers = new Headers();
  const token = accessToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`${API}${path}`, { headers });
  if (!response.ok) {
    throw new ApiError(response.status, await parseError(response));
  }
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

export async function downloadReportPdf(sessionId: string): Promise<void> {
  await downloadFile(`/api/sessions/${sessionId}/report.pdf`, `interactiq-${sessionId}.pdf`);
}

export async function getConfig(): Promise<PublicConfig> {
  return request("/api/config");
}

export interface Classroom {
  classroom_id: string;
  name: string;
  subject?: string | null;
  teacher_name?: string | null;
  owner_user_id?: string | null;
  created_at: string;
}

export interface SessionCreateInput {
  source_type?: string;
  source_platform?: string | null;
  source_url?: string | null;
  consent_recording?: boolean;
  classroom_id?: string | null;
  subject?: string | null;
  lesson_title?: string | null;
  topic?: string | null;
  learning_objectives?: string[];
  key_concepts?: string[];
  syllabus_text?: string | null;
  analyse_video?: boolean;
}

export interface CompareSummary {
  session_id: string;
  title: string;
  duration_s: number | null;
  teacher_talk_s: number | null;
  student_talk_s: number | null;
  speaker_count: number;
  questions: number;
  lesson_relevance_pct: number | null;
}

export async function createSession(title: string, source?: SessionCreateInput): Promise<Session> {
  return request("/api/sessions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title, ...(source || {}) }),
  });
}

export async function listClassrooms(): Promise<Classroom[]> {
  const body = await request<{ classrooms: Classroom[] }>("/api/classrooms");
  return body.classrooms;
}

export async function createClassroom(payload: {
  name: string;
  subject?: string;
  teacher_name?: string;
}): Promise<Classroom> {
  return request("/api/classrooms", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function compareSessions(
  leftId: string,
  rightId: string,
): Promise<{ left: CompareSummary; right: CompareSummary; disclaimer: string }> {
  return request(`/api/compare?left_id=${encodeURIComponent(leftId)}&right_id=${encodeURIComponent(rightId)}`);
}

export async function getGroundTruth(sessionId: string, blank = false): Promise<{ ground_truth: GroundTruthDoc; draft: boolean }> {
  return request(`/api/sessions/${sessionId}/ground-truth${blank ? "?blank=1" : ""}`);
}

export async function saveGroundTruth(
  sessionId: string,
  annotation: GroundTruthDoc,
): Promise<{ ground_truth: GroundTruthDoc; evaluation?: ReportPayload["result"]["evaluation"] }> {
  return request(`/api/sessions/${sessionId}/ground-truth`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ annotation }),
  });
}

export async function submitSpeakerCorrections(
  sessionId: string,
  corrections: Array<Record<string, string | number>>,
  replace = false,
): Promise<{ speaker_intelligence: unknown }> {
  return request(`/api/sessions/${sessionId}/speaker-corrections`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ corrections, replace }),
  });
}

export async function listSessions(): Promise<Session[]> {
  const body = await request<{ sessions: Session[] }>("/api/sessions");
  return body.sessions;
}

export async function getSession(sessionId: string): Promise<Session> {
  return request(`/api/sessions/${sessionId}`);
}

export async function getStatus(sessionId: string): Promise<Session> {
  return request(`/api/sessions/${sessionId}/status`);
}

export interface LessonPlan {
  subject: string;
  lesson_title: string;
  topic: string;
  learning_objectives: string[];
  key_concepts: string[];
  syllabus_text: string;
}

export async function getLesson(sessionId: string): Promise<{ comparing_meaning: boolean }> {
  return request(`/api/sessions/${sessionId}/lesson`);
}

/** The recording is not analysed again; only the comparison with the plan is. */
export async function saveLesson(sessionId: string, plan: LessonPlan): Promise<{ comparing_meaning: boolean }> {
  return request(`/api/sessions/${sessionId}/lesson`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(plan),
  });
}

export async function getReport(sessionId: string): Promise<ReportPayload> {
  return request(`/api/sessions/${sessionId}/report`);
}

export async function deleteSession(sessionId: string): Promise<void> {
  await request(`/api/sessions/${sessionId}`, { method: "DELETE" });
}

export async function startAnalyze(sessionId: string): Promise<Session> {
  return request(`/api/sessions/${sessionId}/analyze`, { method: "POST" });
}

export async function inspectYoutube(url: string): Promise<YoutubeInspect> {
  return request("/api/sources/youtube/inspect", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url }),
  });
}

export async function inspectDrive(url: string): Promise<DriveInspect> {
  return request("/api/sources/drive/inspect", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url }),
  });
}

export async function importDriveFile(
  sessionId: string,
  payload: { file_id: string; access_token: string; url?: string },
): Promise<Session> {
  return request(`/api/sessions/${sessionId}/drive`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function uploadRecording(
  sessionId: string,
  blob: Blob,
  filename: string,
  onProgress?: (ratio: number) => void,
  micBlob?: Blob | null,
): Promise<Session> {
  await refreshIfNeeded(); // the login can run out during a long class
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API}/api/sessions/${sessionId}/recording`);
    const token = accessToken();
    if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    xhr.responseType = "json";
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && onProgress) {
        onProgress(event.loaded / event.total);
      }
    };
    xhr.onerror = () => {
      reject(new ApiError(0, "Upload failed. Check that the InteractIQ backend is running."));
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(xhr.response as Session);
        return;
      }
      const detail =
        xhr.response && typeof xhr.response.detail === "string"
          ? xhr.response.detail
          : `Upload failed (${xhr.status})`;
      reject(new ApiError(xhr.status, detail));
    };
    const form = new FormData();
    form.append("file", blob, filename);
    if (micBlob && micBlob.size > 0) {
      form.append("mic", micBlob, "teacher-mic.webm");
    }
    xhr.send(form);
  });
}
