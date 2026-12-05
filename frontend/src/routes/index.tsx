import type { ReactNode } from "react";
import { Navigate, Route, Routes } from "react-router-dom";

import MainLayout from "../layouts/MainLayout";
import LoginPage from "../modules/auth/LoginPage";
import AuditPage from "../modules/audit/AuditPage";
import CompaniesPage from "../modules/companies/CompaniesPage";
import DashboardPage from "../modules/dashboard/DashboardPage";
import DocumentDetailPage from "../modules/mdr/DocumentDetailPage";
import MdrPage from "../modules/mdr/MdrPage";
import ProjectDetailPage from "../modules/projects/ProjectDetailPage";
import ProjectsPage from "../modules/projects/ProjectsPage";
import CommentsRegisterPage from "../modules/comments/CommentsRegisterPage";
import TransmittalDetailPage from "../modules/transmittals/TransmittalDetailPage";
import TransmittalsPage from "../modules/transmittals/TransmittalsPage";
import MaterialsPage from "../modules/procurement/MaterialsPage";
import MRPage from "../modules/procurement/MRPage";
import PackagesPage from "../modules/procurement/PackagesPage";
import POPage from "../modules/procurement/POPage";
import ProcurementDashboard from "../modules/procurement/ProcurementDashboard";
import VDRLPage from "../modules/procurement/VDRLPage";
import MyTasksPage from "../modules/tasks/MyTasksPage";
import UsersPage from "../modules/users/UsersPage";
import { tokenStorage, useAuth } from "../store/auth";

export function RequireAuth({ children }: { children: ReactNode }) {
  const user = useAuth((s) => s.user);
  if (!user && !tokenStorage.access) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

export default function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<RequireAuth><MainLayout /></RequireAuth>}>
        <Route index element={<DashboardPage />} />
        <Route path="mdr" element={<MdrPage />} />
        <Route path="mdr/:docId" element={<DocumentDetailPage />} />
        <Route path="transmittals" element={<TransmittalsPage />} />
        <Route path="transmittals/:trId" element={<TransmittalDetailPage />} />
        <Route path="comments" element={<CommentsRegisterPage />} />
        <Route path="projects" element={<ProjectsPage />} />
        <Route path="projects/:id" element={<ProjectDetailPage />} />
        <Route path="companies" element={<CompaniesPage />} />
        <Route path="audit" element={<AuditPage />} />
        <Route path="tasks" element={<MyTasksPage />} />
        <Route path="users" element={<UsersPage />} />
        <Route path="procurement" element={<ProcurementDashboard />} />
        <Route path="procurement/materials" element={<MaterialsPage />} />
        <Route path="procurement/packages" element={<PackagesPage />} />
        <Route path="procurement/mr" element={<MRPage />} />
        <Route path="procurement/mr/:mrId" element={<MRPage />} />
        <Route path="procurement/po" element={<POPage />} />
        <Route path="procurement/vdrl" element={<VDRLPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
