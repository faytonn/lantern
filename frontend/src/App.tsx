import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router";

import { LoadingBlock } from "@/components/ui";
import { useAuth } from "@/hooks/useAuth";
import { LoginPage, RegisterPage } from "@/pages/AuthPages";
import ProjectLayout from "@/pages/ProjectLayout";
import ProjectsPage from "@/pages/ProjectsPage";

const ExplorerPage = lazy(() => import("@/features/explorer/ExplorerPage"));
const DatasetPage = lazy(() => import("@/features/dataset/DatasetPage"));
const EvaluationPage = lazy(() => import("@/features/evaluation/EvaluationPage"));
const ReviewPage = lazy(() => import("@/features/review/ReviewPage"));
const SystemsPage = lazy(() => import("@/features/systems/SystemsPage"));
const HistoryPage = lazy(() => import("@/features/history/HistoryPage"));
const SettingsPage = lazy(() => import("@/features/projects/SettingsPage"));
const ProfilePage = lazy(() => import("@/pages/ProfilePage"));

function RequireAuth({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <LoadingBlock className="h-full" />;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  return <>{children}</>;
}

const page = (el: ReactNode) => <Suspense fallback={<LoadingBlock className="h-full" />}>{el}</Suspense>;

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/" element={<RequireAuth><ProjectsPage /></RequireAuth>} />
      <Route path="/profile" element={<RequireAuth>{page(<ProfilePage />)}</RequireAuth>} />
      <Route path="/p/:pid" element={<RequireAuth><ProjectLayout /></RequireAuth>}>
        <Route index element={<Navigate to="explore" replace />} />
        <Route path="explore" element={page(<ExplorerPage />)} />
        <Route path="data" element={page(<DatasetPage />)} />
        <Route path="evaluation" element={page(<EvaluationPage />)} />
        <Route path="review" element={page(<ReviewPage />)} />
        <Route path="systems" element={page(<SystemsPage />)} />
        <Route path="history" element={page(<HistoryPage />)} />
        <Route path="settings" element={page(<SettingsPage />)} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
