import { Spin } from "antd";
import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, Route, Routes } from "react-router-dom";

import MainLayout from "../layouts/MainLayout";
import LoginPage from "../modules/auth/LoginPage";
import { tokenStorage, useAuth } from "../store/auth";

// Code-splitting (Phase 8): every module below is loaded on first use, so the first page load stays small.
const DashboardPage = lazy(() => import("../modules/dashboard/DashboardPage"));
const AuditPage = lazy(() => import("../modules/audit/AuditPage"));
const CompaniesPage = lazy(() => import("../modules/companies/CompaniesPage"));
const DocumentDetailPage = lazy(() => import("../modules/mdr/DocumentDetailPage"));
const MdrPage = lazy(() => import("../modules/mdr/MdrPage"));
const ProjectDetailPage = lazy(() => import("../modules/projects/ProjectDetailPage"));
const ProjectsPage = lazy(() => import("../modules/projects/ProjectsPage"));
const CommentsRegisterPage = lazy(() => import("../modules/comments/CommentsRegisterPage"));
const TransmittalDetailPage = lazy(() => import("../modules/transmittals/TransmittalDetailPage"));
const TransmittalsPage = lazy(() => import("../modules/transmittals/TransmittalsPage"));
const MaterialsPage = lazy(() => import("../modules/procurement/MaterialsPage"));
const MRPage = lazy(() => import("../modules/procurement/MRPage"));
const PackagesPage = lazy(() => import("../modules/procurement/PackagesPage"));
const POPage = lazy(() => import("../modules/procurement/POPage"));
const ProcurementDashboard = lazy(() => import("../modules/procurement/ProcurementDashboard"));
const VDRLPage = lazy(() => import("../modules/procurement/VDRLPage"));
const MyTasksPage = lazy(() => import("../modules/tasks/MyTasksPage"));
const UsersPage = lazy(() => import("../modules/users/UsersPage"));
const TQPage = lazy(() => import("../modules/tq/TQPage"));
const ReportsPage = lazy(() => import("../modules/reports/ReportsPage"));
const SystemStatusPage = lazy(() => import("../modules/system/SystemStatusPage"));

export function RequireAuth({ children }: { children: ReactNode }) {
  const user = useAuth((s) => s.user);
  if (!user && !tokenStorage.access) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

const L = (el: ReactNode) => <Suspense fallback={<Spin style={{ display: "block", margin: 48 }} />}>{el}</Suspense>;

export default function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<RequireAuth><MainLayout /></RequireAuth>}>
        <Route index element={L(<DashboardPage />)} />
        <Route path="mdr" element={L(<MdrPage />)} />
        <Route path="mdr/:docId" element={L(<DocumentDetailPage />)} />
        <Route path="transmittals" element={L(<TransmittalsPage />)} />
        <Route path="transmittals/:trId" element={L(<TransmittalDetailPage />)} />
        <Route path="comments" element={L(<CommentsRegisterPage />)} />
        <Route path="tq" element={L(<TQPage />)} />
        <Route path="tq/:tqId" element={L(<TQPage />)} />
        <Route path="reports" element={L(<ReportsPage />)} />
        <Route path="system" element={L(<SystemStatusPage />)} />
        <Route path="projects" element={L(<ProjectsPage />)} />
        <Route path="projects/:id" element={L(<ProjectDetailPage />)} />
        <Route path="companies" element={L(<CompaniesPage />)} />
        <Route path="audit" element={L(<AuditPage />)} />
        <Route path="tasks" element={L(<MyTasksPage />)} />
        <Route path="users" element={L(<UsersPage />)} />
        <Route path="procurement" element={L(<ProcurementDashboard />)} />
        <Route path="procurement/materials" element={L(<MaterialsPage />)} />
        <Route path="procurement/packages" element={L(<PackagesPage />)} />
        <Route path="procurement/mr" element={L(<MRPage />)} />
        <Route path="procurement/mr/:mrId" element={L(<MRPage />)} />
        <Route path="procurement/po" element={L(<POPage />)} />
        <Route path="procurement/vdrl" element={L(<VDRLPage />)} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
