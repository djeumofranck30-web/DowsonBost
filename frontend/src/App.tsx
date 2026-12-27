import { useEffect, useRef, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth/AuthContext";
import { MessagesPage } from "./components/Chat";
import { CompanyLayout, Layout, SchoolLayout } from "./components/Layout";
import { Problem } from "./components/Problem";
import { VoiceAssistant } from "./voice/VoiceAssistant";
import { AlertsPage } from "./pages/AlertsPage";
import { AllOffersPage } from "./pages/AllOffersPage";
import { AnalysisPage } from "./pages/AnalysisPage";
import { AnalysisResultsPage } from "./pages/AnalysisResultsPage";
import { ApprenticeshipsPage } from "./pages/ApprenticeshipsPage";
import { ApplicationsPage } from "./pages/ApplicationsPage";
import { DashboardPage } from "./pages/DashboardPage";
import { ForgotPasswordPage } from "./pages/ForgotPasswordPage";
import { GoogleReturnPage } from "./pages/GoogleReturnPage";
import { HomePage } from "./pages/HomePage";
import { LegalPage } from "./pages/LegalPage";
import { LoginPage } from "./pages/LoginPage";
import { MatchingOfferPage, MatchingOffersPage } from "./pages/MatchingOffersPage";
import { PrivacyPage } from "./pages/PrivacyPage";
import { ProfilePage } from "./pages/ProfilePage";
import { PublicOfferPage, VisitorOfferPage } from "./pages/PublicOfferPage";
import { RulesPage } from "./pages/RulesPage";
import { TermsPage } from "./pages/TermsPage";
import { RecommendPage } from "./pages/RecommendPage";
import { RecommendationPage } from "./pages/RecommendationPage";
import { RegisterPage } from "./pages/RegisterPage";
import { SupportPage } from "./pages/SupportPage";
import { CompanyPage, PublicCompanyPage } from "./pages/CompanyPage";
import { DirectoryPage } from "./pages/DirectoryPage";
import { PublicSchoolPage, SchoolPage } from "./pages/SchoolPage";
import { CandidateSearchPage } from "./pages/company/CandidateSearchPage";
import { CompanyHomePage } from "./pages/company/CompanyHomePage";
import { CompanyProfilePage } from "./pages/company/CompanyProfilePage";
import { CompanyStatsPage } from "./pages/company/CompanyStatsPage";
import { JoinCompanyPage } from "./pages/company/JoinCompanyPage";
import { OfferFormPage } from "./pages/company/OfferFormPage";
import { OfferPage } from "./pages/company/OfferPage";
import { RegisterCompanyPage } from "./pages/company/RegisterCompanyPage";
import { JoinSchoolPage } from "./pages/school/JoinSchoolPage";
import { RegisterSchoolPage } from "./pages/school/RegisterSchoolPage";
import { SchoolHomePage } from "./pages/school/SchoolHomePage";
import { SchoolOffersPage } from "./pages/school/SchoolOffersPage";
import { SchoolProfilePage } from "./pages/school/SchoolProfilePage";
import { focusMain, usePageChange } from "./lib/pageChange";
import { forgetReturn, returnLater } from "./lib/returnTo";
import { t, useLanguage } from "./i18n";

function RequireAuth({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  const { pathname } = useLocation();
  const signedIn = useRef(false);
  useEffect(() => {
    if (user) {
      signedIn.current = true;
      forgetReturn();
    } else if (!loading && !signedIn.current) {
      returnLater(pathname); // from a notification or an e-mail, once the session has ended
    }
  }, [user, loading, pathname]);
  if (loading) return <p className="muted center">{t("Chargement…")}</p>;
  if (!user) return <Navigate to="/connexion" replace />;
  return <>{children}</>;
}

const CANDIDATE_ROUTES = (
  <>
    <Route index element={<DashboardPage />} />
    <Route path="profil" element={<ProfilePage />} />
    <Route path="alertes" element={<AlertsPage />} />
    <Route path="analyse" element={<AnalysisPage />} />
    <Route path="analyse/:id" element={<AnalysisResultsPage />} />
    <Route path="candidatures" element={<ApplicationsPage />} />
    <Route path="offres" element={<MatchingOffersPage />} />
    <Route path="offres/:id" element={<MatchingOfferPage />} />
    <Route path="entreprises" element={<DirectoryPage />} />
    <Route path="entreprises/:id" element={<CompanyPage />} />
    <Route path="ecoles/:id" element={<SchoolPage />} />
    <Route path="emplois" element={<AllOffersPage />} />
    <Route path="emplois/:id" element={<PublicOfferPage />} />
    <Route path="alternance" element={<ApprenticeshipsPage />} />
    <Route path="messages" element={<MessagesPage side="candidate" />} />
    <Route path="historique" element={<Navigate to="/" replace />} />
    <Route path="support" element={<SupportPage />} />
  </>
);

const COMPANY_ROUTES = (
  <>
    <Route index element={<CompanyHomePage />} />
    <Route path="offres" element={<Navigate to="/" replace />} />
    <Route path="offres/nouvelle" element={<OfferFormPage />} />
    <Route path="offres/:id" element={<OfferPage />} />
    <Route path="offres/:id/modifier" element={<OfferFormPage />} />
    <Route path="entreprises/:id" element={<CompanyPage />} />
    <Route path="ecoles/:id" element={<SchoolPage />} />
    <Route path="emplois/:id" element={<PublicOfferPage />} />
    <Route path="statistiques" element={<CompanyStatsPage />} />
    <Route path="recommander" element={<RecommendPage />} />
    <Route path="candidats" element={<CandidateSearchPage />} />
    <Route path="messages" element={<MessagesPage side="company" />} />
    <Route path="support" element={<SupportPage />} />
    <Route path="profil" element={<CompanyProfilePage />} />
  </>
);

const SCHOOL_ROUTES = (
  <>
    <Route index element={<SchoolHomePage />} />
    <Route path="offres" element={<SchoolOffersPage />} />
    <Route path="emplois/:id" element={<PublicOfferPage />} />
    <Route path="entreprises/:id" element={<CompanyPage />} />
    <Route path="ecoles/:id" element={<SchoolPage />} />
    <Route path="recommander" element={<RecommendPage />} />
    <Route path="support" element={<SupportPage tour={false} />} />
    <Route path="profil" element={<SchoolProfilePage />} />
  </>
);

export function App() {
  useLanguage(); // draws every page again when the language changes
  const { user, loading, unreachable } = useAuth();
  const said = usePageChange();
  // The routes depend on the kind of account: wait before following a deep link.
  if (loading) return <p className="muted center">{t("Chargement…")}</p>;
  if (unreachable && !user) return <Problem message={unreachable} />;
  const company = user?.account_type === "company";
  const school = user?.account_type === "school";
  return (
    <>
      <a
        className="skip-link"
        href="#main"
        onClick={(event) => {
          event.preventDefault(); // the address of the page stays as it is
          focusMain();
        }}
      >
        {t("Aller au contenu")}
      </a>
      <p ref={said} className="sr-only" aria-live="polite" />
      <Routes>
        {user ? null : <Route index element={<HomePage />} />}
        {user ? null : <Route path="/entreprises/:id" element={<PublicCompanyPage />} />}
        {user ? null : <Route path="/ecoles/:id" element={<PublicSchoolPage />} />}
        {user ? null : <Route path="/emplois/:id" element={<VisitorOfferPage />} />}
        <Route path="/connexion" element={<LoginPage />} />
        <Route path="/connexion/google" element={<GoogleReturnPage />} />
        <Route path="/inscription" element={<RegisterPage />} />
        <Route path="/inscription-entreprise" element={<RegisterCompanyPage />} />
        <Route path="/rejoindre" element={<JoinCompanyPage />} />
        <Route path="/inscription-ecole" element={<RegisterSchoolPage />} />
        <Route path="/ecole" element={<JoinSchoolPage />} />
        <Route path="/recommandation" element={<RecommendationPage />} />
        <Route path="/mot-de-passe-oublie" element={<ForgotPasswordPage />} />
        <Route path="/mentions-legales" element={<LegalPage />} />
        <Route path="/conditions" element={<TermsPage />} />
        <Route path="/regles" element={<RulesPage />} />
        <Route path="/confidentialite" element={<PrivacyPage />} />
        <Route
          element={
            <RequireAuth>
              {company ? <CompanyLayout /> : school ? <SchoolLayout /> : <Layout />}
            </RequireAuth>
          }
        >
          {company ? COMPANY_ROUTES : school ? SCHOOL_ROUTES : CANDIDATE_ROUTES}
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      {school ? null : <VoiceAssistant />}
    </>
  );
}
