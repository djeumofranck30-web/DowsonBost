import type { ReactNode } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth/AuthContext";
import { Layout } from "./components/Layout";
import { AlertsPage } from "./pages/AlertsPage";
import { AnalysisPage } from "./pages/AnalysisPage";
import { AnalysisResultsPage } from "./pages/AnalysisResultsPage";
import { ApplicationsPage } from "./pages/ApplicationsPage";
import { DashboardPage } from "./pages/DashboardPage";
import { ForgotPasswordPage } from "./pages/ForgotPasswordPage";
import { LegalPage } from "./pages/LegalPage";
import { LoginPage } from "./pages/LoginPage";
import { PrivacyPage } from "./pages/PrivacyPage";
import { ProfilePage } from "./pages/ProfilePage";
import { RegisterPage } from "./pages/RegisterPage";
import { SupportPage } from "./pages/SupportPage";
import { t, useLanguage } from "./i18n";

function RequireAuth({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  if (loading) return <p className="muted center">{t("Chargement…")}</p>;
  if (!user) return <Navigate to="/connexion" replace />;
  return <>{children}</>;
}

export function App() {
  useLanguage(); // draws every page again when the language changes
  return (
    <Routes>
      <Route path="/connexion" element={<LoginPage />} />
      <Route path="/inscription" element={<RegisterPage />} />
      <Route path="/mot-de-passe-oublie" element={<ForgotPasswordPage />} />
      <Route path="/mentions-legales" element={<LegalPage />} />
      <Route path="/confidentialite" element={<PrivacyPage />} />
      <Route
        element={
          <RequireAuth>
            <Layout />
          </RequireAuth>
        }
      >
        <Route index element={<DashboardPage />} />
        <Route path="profil" element={<ProfilePage />} />
        <Route path="alertes" element={<AlertsPage />} />
        <Route path="analyse" element={<AnalysisPage />} />
        <Route path="analyse/:id" element={<AnalysisResultsPage />} />
        <Route path="candidatures" element={<ApplicationsPage />} />
        <Route path="historique" element={<Navigate to="/" replace />} />
        <Route path="support" element={<SupportPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
