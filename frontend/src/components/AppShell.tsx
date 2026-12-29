import { NavLink, Outlet } from "react-router-dom";
import { Building2, Clapperboard, GitCompare, History, Plus, School, Settings, UserRound } from "lucide-react";
import { useAuth } from "../lib/AuthProvider";
import { Invitations } from "./Invitations";

const linkClass = ({ isActive }: { isActive: boolean }) =>
  `inline-flex items-center gap-2 rounded-full px-4 py-2 text-sm font-medium ${
    isActive ? "bg-accent-soft text-accent" : "text-muted hover:bg-white hover:text-ink"
  }`;

export function AppShell() {
  const { profile, logout, authRequired } = useAuth();
  return (
    <div className="min-h-screen">
      <header className="no-print border-b border-line bg-white">
        <div className="mx-auto flex max-w-6xl flex-col items-start justify-between gap-4 px-4 py-4 md:flex-row md:items-center md:px-6">
          <NavLink to="/" className="flex items-center gap-3">
            <span className="grid h-10 w-10 place-items-center rounded-2xl bg-accent text-sm font-semibold text-white">
              IQ
            </span>
            <span>
              <span className="block text-lg font-semibold tracking-tight">InteractIQ</span>
              <span className="block text-xs text-muted">An AI Ready School initiative</span>
            </span>
          </NavLink>
          <nav className="flex flex-wrap items-center gap-1" aria-label="Primary">
            <NavLink to="/start" className={linkClass}>
              <Plus size={16} aria-hidden />
              Start session
            </NavLink>
            <NavLink to="/classrooms" className={linkClass}>
              <School size={16} aria-hidden />
              Classrooms
            </NavLink>
            <NavLink to="/schools" className={linkClass}>
              <Building2 size={16} aria-hidden />
              School
            </NavLink>
            <NavLink to="/compare" className={linkClass}>
              <GitCompare size={16} aria-hidden />
              Compare
            </NavLink>
            <NavLink to="/sessions" className={linkClass}>
              <History size={16} aria-hidden />
              History
            </NavLink>
            <NavLink to="/demo" className={linkClass}>
              <Clapperboard size={16} aria-hidden />
              Demo
            </NavLink>
            {profile?.role === "admin" ? (
              <NavLink to="/admin" className={linkClass}>
                <Settings size={16} aria-hidden />
                Admin
              </NavLink>
            ) : null}
            <NavLink to="/profile" className={linkClass}>
              <UserRound size={16} aria-hidden />
              {profile?.display_name || "Profile"}
            </NavLink>
            {authRequired ? (
              <button type="button" className="rounded-full px-4 py-2 text-sm font-medium text-muted hover:bg-white hover:text-ink" onClick={() => void logout()}>
                Sign out
              </button>
            ) : null}
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-10 md:px-6">
        {profile?.invitations ? <Invitations /> : null}
        <Outlet />
      </main>
    </div>
  );
}
