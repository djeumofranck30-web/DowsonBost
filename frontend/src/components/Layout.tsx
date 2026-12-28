import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, Outlet, useLocation } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { get } from "../api/client";
import { useCompanyHome } from "../api/company";
import { closedPage, useClosedFeatures } from "../api/features";
import { useSchoolHome } from "../api/school";
import type { AnalysisJob, Workspace } from "../api/types";
import { ClosedPage } from "./ClosedPage";
import { Icon, type IconName } from "./Icon";
import { isActive } from "./JobProgress";
import { Logo } from "./Logo";
import { Notices } from "./Notices";
import { CompanyLogo } from "./OfferImage";
import { Avatar, useProfilePhoto } from "./ProfilePhoto";
import { ThemeButton } from "./ThemeButton";
import { Tour, useTour } from "./Tour";
import { useAuth } from "../auth/AuthContext";
import { msg, t } from "../i18n";
import { PageArrival } from "../lib/pages";

interface NavItem {
  icon: IconName;
  to: string;
  label: string;
  end?: boolean;
}

const NAV: NavItem[] = [
  { icon: "home", to: "/", label: msg("Accueil"), end: true },
  { icon: "scan", to: "/analyse", label: msg("Analyse de CV") },
  { icon: "briefcase", to: "/offres", label: msg("Offres des entreprises") },
  { icon: "graduate", to: "/alternance", label: msg("Alternance") },
  { icon: "building", to: "/entreprises", label: msg("Entreprises et écoles") },
  { icon: "calendar", to: "/rencontres", label: msg("Forums et rencontres") },
  { icon: "trend", to: "/salaires", label: msg("Salaires et compétences") },
  { icon: "send", to: "/candidatures", label: msg("Candidatures") },
  { icon: "bell", to: "/alertes", label: msg("Alertes") },
  { icon: "chat", to: "/messages", label: msg("Messages") },
  { icon: "help", to: "/support", label: msg("Support") },
  { icon: "user", to: "/profil", label: msg("Profil") },
];

const COMPANY_NAV: NavItem[] = [
  { icon: "briefcase", to: "/", label: msg("Mes offres"), end: true },
  { icon: "chart", to: "/statistiques", label: msg("Statistiques") },
  { icon: "search", to: "/candidats", label: msg("Rechercher des candidats") },
  { icon: "bookmark", to: "/vivier", label: msg("Vivier de candidats") },
  { icon: "chat", to: "/messages", label: msg("Messages") },
  { icon: "calendar", to: "/rencontres", label: msg("Forums et rencontres") },
  { icon: "paper", to: "/contrats", label: msg("Contrats et stages") },
  { icon: "share", to: "/recommander", label: msg("Recommander") },
  { icon: "help", to: "/support", label: msg("Administrateur") },
  { icon: "building", to: "/profil", label: msg("Mon entreprise") },
];

const SCHOOL_NAV: NavItem[] = [
  { icon: "graduate", to: "/", label: msg("Mes élèves"), end: true },
  { icon: "people", to: "/eleves", label: msg("Classes et suivi") },
  { icon: "briefcase", to: "/offres", label: msg("Offres") },
  { icon: "calendar", to: "/rencontres", label: msg("Forums et rencontres") },
  { icon: "paper", to: "/contrats", label: msg("Contrats et stages") },
  { icon: "chart", to: "/bilan", label: msg("Bilan") },
  { icon: "share", to: "/recommander", label: msg("Recommander") },
  { icon: "help", to: "/support", label: msg("Administrateur") },
  { icon: "building", to: "/profil", label: msg("Mon école") },
];

/** While an analysis runs the figures move quickly; otherwise once a minute is enough. */
export function useWorkspace() {
  return useQuery({
    queryKey: ["workspace"],
    queryFn: () => get<Workspace>("/me/workspace"),
    refetchInterval: (query) => (isActive(query.state.data?.latest_job) ? 4000 : 60_000),
  });
}

export function Layout() {
  const { data } = useWorkspace();
  const queryClient = useQueryClient();
  const analyses = data?.analyses.length;
  const status = data?.latest_job?.status;
  // A finished analysis brings new offers to the home page.
  useEffect(() => {
    if (status === "completed") queryClient.invalidateQueries({ queryKey: ["today"] });
  }, [status, analyses, queryClient]);
  const unread = useMemo(() => data && { "/support": data.support_unread ?? 0, "/messages": data.company_unread ?? 0 }, [data]);
  return <Shell nav={NAV} unread={unread} job={data?.latest_job} fresh={analyses === 0} />;
}

export function CompanyLayout() {
  const { data } = useCompanyHome();
  const unread = useMemo(() => data && { "/support": data.support_unread ?? 0, "/messages": data.unread ?? 0 }, [data]);
  const logo = data?.company?.logo ? <CompanyLogo company={data.company} size={36} /> : undefined;
  const role = useAuth().user?.company_role;
  // A recruiter limited to some offers does not see the people the whole company keeps.
  const nav = useMemo(() => (role === "offers" ? COMPANY_NAV.filter((item) => item.to !== "/vivier") : COMPANY_NAV), [role]);
  return <Shell nav={nav} unread={unread} logo={logo} fresh={data?.offers.length === 0} />;
}

export function SchoolLayout() {
  const { data } = useSchoolHome();
  const unread = useMemo(() => data && { "/support": data.support_unread }, [data]);
  return <Shell nav={SCHOOL_NAV} unread={unread} />;
}

/** Yellow mark that slides behind the current page of the menu. */
function useMarker(pathname: string, entries: number) {
  const nav = useRef<HTMLElement>(null);
  const [place, setPlace] = useState({ top: 0, height: 0 });
  useLayoutEffect(() => {
    const element = nav.current;
    if (!element) return;
    const measure = () => {
      const current = element.querySelector<HTMLElement>('[aria-current="page"]');
      const next = { top: current?.offsetTop ?? 0, height: current?.offsetHeight ?? 0 };
      setPlace((last) => (last.top === next.top && last.height === next.height ? last : next));
    };
    measure();
    if (typeof ResizeObserver !== "function") return;
    const observer = new ResizeObserver(measure); // menu opened on a phone, other language…
    observer.observe(element);
    return () => observer.disconnect();
  }, [pathname, entries]);
  return { nav, place };
}

interface ShellProps {
  nav: NavItem[];
  unread?: Record<string, number>;
  job?: AnalysisJob | null;
  /** Shown instead of the photo of the user. */
  logo?: ReactNode;
  /** Nothing done yet with this account: the guided tour opens. */
  fresh?: boolean;
}

function Shell({ nav: entries, unread, job, logo, fresh = false }: ShellProps) {
  const { user, logout } = useAuth();
  const { pathname } = useLocation();
  const closed = useClosedFeatures();
  const nav = useMemo(() => entries.filter((item) => !closedPage(closed, item.to)), [entries, closed]);
  const shut = closedPage(closed, pathname);
  const total = Object.values(unread ?? {}).reduce((sum, count) => sum + count, 0);
  const photo = useProfilePhoto(["company", "school"].includes(user?.account_type ?? "") ? undefined : user?.id); // they have no photo
  const [menuOpen, setMenuOpen] = useState(false); // phones only
  const tour = useTour(user?.id, fresh);
  const marker = useMarker(pathname, nav.length);
  // The new page comes from below when its entry is lower in the menu, from above otherwise.
  // « Toutes les offres » is a part of « Offres des entreprises ».
  const current = pathname.startsWith("/emplois") ? "/offres" : pathname;
  const place = nav.findIndex((item) => (item.end ? current === item.to : current.startsWith(item.to)));
  const [travel, setTravel] = useState({ place, down: true });
  if (travel.place !== place) setTravel({ place, down: place > travel.place });

  return (
    <div className="shell">
      <aside className={`sidebar ${menuOpen ? "menu-open" : ""}`}>
        <Logo />
        <button
          type="button"
          className="nav-link menu-toggle"
          aria-expanded={menuOpen}
          aria-controls="menu"
          onClick={() => setMenuOpen((open) => !open)}
        >
          <Icon name={menuOpen ? "close" : "menu"} />
          {menuOpen ? t("Fermer") : t("Menu")}
          {!menuOpen && total > 0 ? <span className="badge">{total}</span> : null}
        </button>
        <nav ref={marker.nav} id="menu" aria-label={t("Menu")}>
          <span className="nav-marker" style={{ transform: `translateY(${marker.place.top}px)`, height: marker.place.height }} />
          {nav.map((item, index) => (
            <Link
              key={item.to}
              to={item.to}
              className={`nav-link ${index === place ? "active" : ""}`}
              aria-current={index === place ? "page" : undefined}
              onClick={() => setMenuOpen(false)}
            >
              <Icon name={item.icon} />
              <span className="nav-label">{t(item.label)}</span>
              {unread && unread[item.to] > 0 ? (
                <span className="badge" key={unread[item.to]}>
                  {unread[item.to]}
                </span>
              ) : null}
            </Link>
          ))}
        </nav>
        <div className="sidebar-user">
          {logo ?? <Avatar url={photo} name={user?.full_name ?? ""} size={36} />}
          <span>{user?.full_name}</span>
        </div>
        <ThemeButton inMenu />
        <button type="button" className="nav-link nav-foot" onClick={logout}>
          <Icon name="exit" />
          {t("Se déconnecter")}
        </button>
      </aside>
      <main className="content" id="main" tabIndex={-1}>
        <div className={`route ${travel.down ? "" : "route-up"}`} key={pathname}>
          <PageArrival>
            {shut ? <ClosedPage feature={shut} /> : <Outlet />}
          </PageArrival>
        </div>
      </main>
      <Notices unread={unread} job={job} />
      {tour.open ? <Tour company={user?.account_type === "company"} onMenu={setMenuOpen} onClose={tour.close} /> : null}
    </div>
  );
}
