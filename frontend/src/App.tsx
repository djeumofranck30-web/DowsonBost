import { Suspense, useEffect, useRef, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { getToken } from "./api/client";
import { closedPage, useClosedFeatures } from "./api/features";
import { useAuth } from "./auth/AuthContext";
import { ClosedPage } from "./components/ClosedPage";
import { CompanyLayout, Layout, SchoolLayout } from "./components/Layout";
import { Problem } from "./components/Problem";
import { PageWaiting } from "./components/ui";
import { VisitorFrame } from "./components/VisitorFrame";
import { HomePage } from "./pages/HomePage";
import { LoginPage } from "./pages/LoginPage";
import { loadSoon, page, PageArrival } from "./lib/pages";
import { focusMain, usePageChange } from "./lib/pageChange";
import { forgetReturn, returnLater } from "./lib/returnTo";
import { t, useLanguage } from "./i18n";

const MessagesPage = page(() => import("./components/Chat").then((file) => file.MessagesPage));
const VoiceAssistant = page(() => import("./voice/VoiceAssistant").then((file) => file.VoiceAssistant));
const AlertsPage = page(() => import("./pages/AlertsPage").then((file) => file.AlertsPage));
const AllOffersPage = page(() => import("./pages/AllOffersPage").then((file) => file.AllOffersPage));
const VisitorOffersPage = page(() => import("./pages/AllOffersPage").then((file) => file.VisitorOffersPage));
const AnalysisPage = page(() => import("./pages/AnalysisPage").then((file) => file.AnalysisPage));
const AnalysisResultsPage = page(() => import("./pages/AnalysisResultsPage").then((file) => file.AnalysisResultsPage));
const ApprenticeshipsPage = page(() => import("./pages/ApprenticeshipsPage").then((file) => file.ApprenticeshipsPage));
const ApplicationsPage = page(() => import("./pages/ApplicationsPage").then((file) => file.ApplicationsPage));
const DashboardPage = page(() => import("./pages/DashboardPage").then((file) => file.DashboardPage));
const ForgotPasswordPage = page(() => import("./pages/ForgotPasswordPage").then((file) => file.ForgotPasswordPage));
const GoogleReturnPage = page(() => import("./pages/GoogleReturnPage").then((file) => file.GoogleReturnPage));
const LegalPage = page(() => import("./pages/LegalPage").then((file) => file.LegalPage));
const MatchingOfferPage = page(() => import("./pages/MatchingOffersPage").then((file) => file.MatchingOfferPage));
const MatchingOffersPage = page(() => import("./pages/MatchingOffersPage").then((file) => file.MatchingOffersPage));
const PrivacyPage = page(() => import("./pages/PrivacyPage").then((file) => file.PrivacyPage));
const ProfilePage = page(() => import("./pages/ProfilePage").then((file) => file.ProfilePage));
const PublicOfferPage = page(() => import("./pages/PublicOfferPage").then((file) => file.PublicOfferPage));
const VisitorOfferPage = page(() => import("./pages/PublicOfferPage").then((file) => file.VisitorOfferPage));
const ReviewsPage = page(() => import("./pages/ReviewsPage").then((file) => file.ReviewsPage));
const RulesPage = page(() => import("./pages/RulesPage").then((file) => file.RulesPage));
const TermsPage = page(() => import("./pages/TermsPage").then((file) => file.TermsPage));
const RecommendPage = page(() => import("./pages/RecommendPage").then((file) => file.RecommendPage));
const RecommendationPage = page(() => import("./pages/RecommendationPage").then((file) => file.RecommendationPage));
const RegisterPage = page(() => import("./pages/RegisterPage").then((file) => file.RegisterPage));
const SupportPage = page(() => import("./pages/SupportPage").then((file) => file.SupportPage));
const CompanyPage = page(() => import("./pages/CompanyPage").then((file) => file.CompanyPage));
const PublicCompanyPage = page(() => import("./pages/CompanyPage").then((file) => file.PublicCompanyPage));
const DirectoryPage = page(() => import("./pages/DirectoryPage").then((file) => file.DirectoryPage));
const PublicSchoolPage = page(() => import("./pages/SchoolPage").then((file) => file.PublicSchoolPage));
const SchoolPage = page(() => import("./pages/SchoolPage").then((file) => file.SchoolPage));
const CandidateSearchPage = page(() => import("./pages/company/CandidateSearchPage").then((file) => file.CandidateSearchPage));
const CompanyHomePage = page(() => import("./pages/company/CompanyHomePage").then((file) => file.CompanyHomePage));
const CompanyProfilePage = page(() => import("./pages/company/CompanyProfilePage").then((file) => file.CompanyProfilePage));
const CompanyStatsPage = page(() => import("./pages/company/CompanyStatsPage").then((file) => file.CompanyStatsPage));
const JoinCompanyPage = page(() => import("./pages/company/JoinCompanyPage").then((file) => file.JoinCompanyPage));
const OfferFormPage = page(() => import("./pages/company/OfferFormPage").then((file) => file.OfferFormPage));
const ComparePage = page(() => import("./pages/company/ComparePage").then((file) => file.ComparePage));
const OfferPage = page(() => import("./pages/company/OfferPage").then((file) => file.OfferPage));
const RegisterCompanyPage = page(() => import("./pages/company/RegisterCompanyPage").then((file) => file.RegisterCompanyPage));
const ContractsPage = page(() => import("./pages/ContractsPage").then((file) => file.ContractsPage));
const EventsPage = page(() => import("./pages/EventsPage").then((file) => file.EventsPage));
const ImportOffersPage = page(() => import("./pages/company/ImportOffersPage").then((file) => file.ImportOffersPage));
const InterviewRoomPage = page(() => import("./pages/InterviewRoomPage").then((file) => file.InterviewRoomPage));
const PoolPage = page(() => import("./pages/company/PoolPage").then((file) => file.PoolPage));
const PracticePage = page(() => import("./pages/PracticePage").then((file) => file.PracticePage));
const PracticeRunPage = page(() => import("./pages/PracticeRunPage").then((file) => file.PracticeRunPage));
const ParentalConsentPage = page(() => import("./pages/ParentalConsentPage").then((file) => file.ParentalConsentPage));
const InvitationPage = page(() => import("./pages/InvitationPage").then((file) => file.InvitationPage));
const ReferralPage = page(() => import("./pages/ReferralPage").then((file) => file.ReferralPage));
const ExtensionPage = page(() => import("./pages/ExtensionPage").then((file) => file.ExtensionPage));
const SaveOfferPage = page(() => import("./pages/SaveOfferPage").then((file) => file.SaveOfferPage));
const NewJobPage = page(() => import("./pages/NewJobPage").then((file) => file.NewJobPage));
const CareerChangePage = page(() => import("./pages/CareerChangePage").then((file) => file.CareerChangePage));
const SalariesPage = page(() => import("./pages/SalariesPage").then((file) => file.SalariesPage));
const SchoolEventsPage = page(() => import("./pages/school/SchoolEventsPage").then((file) => file.SchoolEventsPage));
const StudentsPage = page(() => import("./pages/school/StudentsPage").then((file) => file.StudentsPage));
const JoinSchoolPage = page(() => import("./pages/school/JoinSchoolPage").then((file) => file.JoinSchoolPage));
const RegisterSchoolPage = page(() => import("./pages/school/RegisterSchoolPage").then((file) => file.RegisterSchoolPage));
const SchoolHomePage = page(() => import("./pages/school/SchoolHomePage").then((file) => file.SchoolHomePage));
const SchoolOffersPage = page(() => import("./pages/school/SchoolOffersPage").then((file) => file.SchoolOffersPage));
const SchoolReportPage = page(() => import("./pages/school/SchoolReportPage").then((file) => file.SchoolReportPage));
const SchoolProfilePage = page(() => import("./pages/school/SchoolProfilePage").then((file) => file.SchoolProfilePage));

/** Pages of the menu, by kind of account and start of their address: see `loadSoon`. */
const MENU: Record<string, Record<string, { load: () => Promise<unknown> }>> = {
  candidate: {
    "": DashboardPage,
    offres: MatchingOffersPage,
    emplois: AllOffersPage,
    alternance: ApprenticeshipsPage,
    rencontres: EventsPage,
    salaires: SalariesPage,
    candidatures: ApplicationsPage,
    messages: MessagesPage,
    entreprises: DirectoryPage,
    profil: ProfilePage,
  },
  company: {
    "": CompanyHomePage,
    offres: OfferPage,
    "offres/nouvelle": OfferFormPage,
    candidats: CandidateSearchPage,
    vivier: PoolPage,
    messages: MessagesPage,
    rencontres: EventsPage,
    contrats: ContractsPage,
    statistiques: CompanyStatsPage,
    profil: CompanyProfilePage,
  },
  school: {
    "": SchoolHomePage,
    eleves: StudentsPage,
    offres: SchoolOffersPage,
    rencontres: SchoolEventsPage,
    contrats: ContractsPage,
    bilan: SchoolReportPage,
    recommander: RecommendPage,
    profil: SchoolProfilePage,
  },
};

// Someone who comes back: their page is downloaded while the server says who they are.
const ACCOUNT_KEY = "dowsonbost.account";
if (getToken()) {
  const pages = MENU[localStorage.getItem(ACCOUNT_KEY) ?? ""];
  void pages?.[window.location.pathname.split("/")[1]]?.load().catch(() => undefined); // asked again by the page
}

function RequireAuth({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  const { pathname, search, hash } = useLocation();
  const address = pathname + search + hash;
  const signedIn = useRef(false);
  useEffect(() => {
    if (user) {
      signedIn.current = true;
      forgetReturn();
    } else if (!loading && !signedIn.current) {
      returnLater(address); // from a notification, an e-mail or the extension, once the session has ended
    }
  }, [user, loading, address]);
  if (loading) return <PageWaiting />;
  if (!user) return <Navigate to="/connexion" replace />;
  return <>{children}</>;
}

/** A page before signing in, unless the administrators closed it. */
function Visitor({ children }: { children: ReactNode }) {
  const { pathname } = useLocation();
  const shut = closedPage(useClosedFeatures(), pathname);
  if (!shut) return <>{children}</>;
  return (
    <VisitorFrame>
      <ClosedPage feature={shut} visitor />
    </VisitorFrame>
  );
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
    <Route path="rencontres" element={<EventsPage />} />
    <Route path="salaires" element={<SalariesPage />} />
    <Route path="simulation" element={<PracticePage />} />
    <Route path="simulation/:id" element={<PracticeRunPage />} />
    <Route path="extension" element={<ExtensionPage />} />
    <Route path="enregistrer" element={<SaveOfferPage />} />
    <Route path="parrainage" element={<ReferralPage />} />
    <Route path="nouveau-poste" element={<NewJobPage />} />
    <Route path="reconversion" element={<CareerChangePage />} />
    <Route path="entretien/:id" element={<InterviewRoomPage />} />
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
    <Route path="offres/importer" element={<ImportOffersPage />} />
    <Route path="offres/:id" element={<OfferPage />} />
    <Route path="offres/:id/modifier" element={<OfferFormPage />} />
    <Route path="offres/:id/comparer" element={<ComparePage />} />
    <Route path="entreprises/:id" element={<CompanyPage />} />
    <Route path="ecoles/:id" element={<SchoolPage />} />
    <Route path="emplois/:id" element={<PublicOfferPage />} />
    <Route path="statistiques" element={<CompanyStatsPage />} />
    <Route path="recommander" element={<RecommendPage />} />
    <Route path="candidats" element={<CandidateSearchPage />} />
    <Route path="vivier" element={<PoolPage />} />
    <Route path="rencontres" element={<EventsPage />} />
    <Route path="contrats" element={<ContractsPage />} />
    <Route path="entretien/:id" element={<InterviewRoomPage />} />
    <Route path="messages" element={<MessagesPage side="company" />} />
    <Route path="support" element={<SupportPage />} />
    <Route path="profil" element={<CompanyProfilePage />} />
  </>
);

const SCHOOL_ROUTES = (
  <>
    <Route index element={<SchoolHomePage />} />
    <Route path="offres" element={<SchoolOffersPage />} />
    <Route path="eleves" element={<StudentsPage />} />
    <Route path="rencontres" element={<SchoolEventsPage />} />
    <Route path="contrats" element={<ContractsPage />} />
    <Route path="bilan" element={<SchoolReportPage />} />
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
  const account = user?.account_type;
  const silent = useClosedFeatures().some(({ key }) => key === "voice");
  useEffect(() => {
    if (!account) return;
    localStorage.setItem(ACCOUNT_KEY, account);
    return loadSoon(Object.values(MENU[account] ?? {}));
  }, [account]);
  // The routes depend on the kind of account: wait before following a deep link.
  if (loading) return <PageWaiting />;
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
      <PageArrival>
        <Routes>
          {user ? null : <Route index element={<HomePage />} />}
          {user ? null : <Route path="/entreprises/:id" element={<PublicCompanyPage />} />}
          {user ? null : <Route path="/ecoles/:id" element={<PublicSchoolPage />} />}
          {user ? null : <Route path="/emplois" element={<Visitor><VisitorOffersPage /></Visitor>} />}
          {user ? null : <Route path="/emplois/:id" element={<VisitorOfferPage />} />}
          <Route path="/connexion" element={<LoginPage />} />
          <Route path="/connexion/google" element={<GoogleReturnPage />} />
          <Route path="/inscription" element={<Visitor><RegisterPage /></Visitor>} />
          <Route path="/inscription-entreprise" element={<Visitor><RegisterCompanyPage /></Visitor>} />
          <Route path="/rejoindre" element={<JoinCompanyPage />} />
          <Route path="/inscription-ecole" element={<Visitor><RegisterSchoolPage /></Visitor>} />
          <Route path="/ecole" element={<JoinSchoolPage />} />
          <Route path="/invitation" element={<InvitationPage />} />
          <Route path="/accord-parental" element={<ParentalConsentPage />} />
          <Route path="/recommandation" element={<RecommendationPage />} />
          <Route path="/mot-de-passe-oublie" element={<ForgotPasswordPage />} />
          <Route path="/mentions-legales" element={<LegalPage />} />
          <Route path="/conditions" element={<TermsPage />} />
          <Route path="/regles" element={<RulesPage />} />
          <Route path="/avis" element={<ReviewsPage />} />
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
      </PageArrival>
      {school || silent ? null : (
        <Suspense fallback={null}>
          <VoiceAssistant />
        </Suspense>
      )}
    </>
  );
}
