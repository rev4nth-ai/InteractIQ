import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { EmailLinkGate } from "./components/EmailLinkGate";
import { ProtectedRoute } from "./lib/AuthProvider";
import { ClassroomsPage } from "./pages/ClassroomsPage";
import { SchoolsPage } from "./pages/SchoolsPage";
import { StudentPage } from "./pages/StudentPage";
import { DashboardPage } from "./pages/DashboardPage";
import { AuthCallbackPage } from "./pages/AuthCallbackPage";
import { ForgotPasswordPage } from "./pages/ForgotPasswordPage";
import { HistoryPage } from "./pages/HistoryPage";
import { LoginPage } from "./pages/LoginPage";
import { MonitorPage } from "./pages/MonitorPage";
import { ProcessingPage } from "./pages/ProcessingPage";
import { ProfilePage } from "./pages/ProfilePage";
import { RegisterPage } from "./pages/RegisterPage";
import { ResetPasswordPage } from "./pages/ResetPasswordPage";
import { StartClassPage } from "./pages/StartClassPage";

const ClassroomPage = lazy(() => import("./pages/ClassroomPage").then((module) => ({ default: module.ClassroomPage })));
const TestPage = lazy(() => import("./pages/TestPage").then((module) => ({ default: module.TestPage })));
const AnnotatePage = lazy(() => import("./pages/AnnotatePage").then((module) => ({ default: module.AnnotatePage })));
const AdminPage = lazy(() => import("./pages/AdminPage").then((module) => ({ default: module.AdminPage })));
const ReportPage = lazy(() => import("./pages/ReportPage").then((module) => ({ default: module.ReportPage })));
const DemoPage = lazy(() => import("./pages/DemoPage").then((module) => ({ default: module.DemoPage })));
const ComparePage = lazy(() => import("./pages/ComparePage").then((module) => ({ default: module.ComparePage })));

export function App() {
  return (
    <EmailLinkGate>
    <Suspense fallback={<p className="p-6 text-sm text-muted">Loading page…</p>}>
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/forgot-password" element={<ForgotPasswordPage />} />
      <Route path="/auth/callback" element={<AuthCallbackPage />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route
        element={
          <ProtectedRoute>
            <AppShell />
          </ProtectedRoute>
        }
      >
        <Route path="/" element={<DashboardPage />} />
        <Route path="/demo" element={<DemoPage />} />
        <Route path="/start" element={<StartClassPage />} />
        <Route path="/monitor/:sessionId" element={<MonitorPage />} />
        <Route path="/record/:sessionId" element={<MonitorPage />} />
        <Route path="/processing/:sessionId" element={<ProcessingPage />} />
        <Route path="/report/:sessionId" element={<ReportPage />} />
        <Route path="/sessions" element={<HistoryPage />} />
        <Route path="/classrooms" element={<ClassroomsPage />} />
        <Route path="/classrooms/:classroomId" element={<ClassroomPage />} />
        <Route path="/students/:studentId" element={<StudentPage />} />
        <Route path="/tests/:assessmentId" element={<TestPage />} />
        <Route path="/annotate/:sessionId" element={<AnnotatePage />} />
        <Route path="/admin" element={<AdminPage />} />
        <Route path="/schools" element={<SchoolsPage />} />
        <Route path="/compare" element={<ComparePage />} />
        <Route path="/profile" element={<ProfilePage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
    </Suspense>
    </EmailLinkGate>
  );
}
