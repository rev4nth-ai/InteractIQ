import { request } from "./api";

export interface Account {
  user_id: string;
  email: string | null;
  display_name: string | null;
  role: string;
  pending: boolean;
}

export interface SiteStatus {
  version: string;
  public_base_url: string | null;
  database: { ready: boolean; backend: string; error?: string };
  storage: Record<string, unknown>;
  ai: { ready: boolean; model: string | null; reason?: string };
  video_analysis: boolean;
  disk: { free_gb: number; total_gb: number };
  memory: { total_gb: number; available_gb: number } | null;
  sessions: Record<string, number>;
  failed_sessions: Array<{ session_id: string; title: string; error: string | null; updated_at: string }>;
  accounts_waiting: number;
}

export interface Activity {
  id: number;
  at: string;
  email: string | null;
  action: string;
  object_type: string;
  object_id: string | null;
}

export interface Usage {
  usage: Array<{ month: string; school: string; recordings: number; hours: number; processing_hours: number }>;
  note: string;
}

export const getAccounts = () => request<{ users: Account[] }>("/api/users").then((body) => body.users);
export const setRole = (id: string, role: string) =>
  request<Account>(`/api/users/${id}/role`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ role }) });
export const getStatus = () => request<SiteStatus>("/api/admin/status");
export const getActivity = () => request<{ activity: Activity[] }>("/api/admin/activity").then((body) => body.activity);
export const getUsage = () => request<Usage>("/api/admin/usage");
