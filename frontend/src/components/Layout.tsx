import { useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import { Link, Outlet, useLocation } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { get } from "../api/client";
import { useCompanyHome } from "../api/company";
import { closedPage, useClosedFeatures } from "../api/features";
import { useSchoolHome } from "../api/school";
import type { AnalysisJob, Workspace } from "../api/types";
import { AiAccessCard } from "./AiAccessCard";
import { ClosedPage } from "./ClosedPage";
import { Icon, type IconName } from "./Icon";
import { isActive } from "./JobProgress";
import { LegalLinks } from "./LegalLinks";
import { Logo } from "./Logo";
import { MotionButton } from "./MotionButton";
import { Notices } from "./Notices";
import { CompanyLogo } from "./OfferImage";
import { Avatar, useProfilePhoto } from "./ProfilePhoto";
import { ThemeButton } from "./ThemeButton";
import { isPhone, Tour, useTour } from "./Tour";
import { useAuth } from "../auth/AuthContext";
import { msg, t } from "../i18n";
import { PageArrival } from "../lib/pages";

interface NavItem {
  icon: IconName;
  to: string;
  label: string;
  end?: boolean;
  /** Behind « Voir plus »: useful, but not every day. */
  more?: boolean;
  /** Name in the bar at the bottom of a phone, for the pages opened most. */
  tab?: string;
}

const HELP: NavItem = { icon: "help", to: "/support", label: msg("Aide") };

const NAV: NavItem[] = [
  { icon: "home", to: "/", label: msg("Accueil"), end: true, tab: msg("Accueil") },
  { icon: "scan", to: "/analyse", label: msg("Analyse de CV"), tab: msg("Mon CV") },
  { icon: "briefcase", to: "/offres", label: msg("Offres des entreprises"), tab: msg("Offres") },
  { icon: "graduate", to: "/alternance", label: msg("Alternance") },
  { icon: "send", to: "/candidatures", label: msg("Candidatures"), tab: msg("Candidatures") },
  { icon: "chat", to: "/messages", label: msg("Messages"), tab: msg("Messages") },
  { icon: "user", to: "/profil", label: msg("Profil") },
  { icon: "building", to: "/entreprises", label: msg("Entreprises et écoles"), more: true },
  { icon: "calendar", to: "/rencontres", label: msg("Forums et rencontres"), more: true },
  { icon: "trend", to: "/salaires", label: msg("Salaires et compétences"), more: true },
  { icon: "bell", to: "/alertes", label: msg("Alertes"), more: true },
  HELP,
];

const COMPANY_NAV: NavItem[] = [
  { icon: "briefcase", to: "/", label: msg("Mes offres"), end: true, tab: msg("Mes offres") },
  { icon: "search", to: "/candidats", label: msg("Rechercher des candidats"), tab: msg("Candidats") },
  { icon: "chat", to: "/messages", label: msg("Messages"), tab: msg("Messages") },
  { icon: "chart", to: "/statistiques", label: msg("Statistiques"), tab: msg("Statistiques") },
  { icon: "building", to: "/profil", label: msg("Mon entreprise"), tab: msg("Entreprise") },
  { icon: "bookmark", to: "/vivier", label: msg("Vivier de candidats"), more: true },
  { icon: "calendar", to: "/rencontres", label: msg("Forums et rencontres"), more: true },
  { icon: "paper", to: "/contrats", label: msg("Contrats et stages"), more: true },
  { icon: "share", to: "/recommander", label: msg("Recommander"), more: true },
  HELP,
];

const SCHOOL_NAV: NavItem[] = [
  { icon: "graduate", to: "/", label: msg("Mes élèves"), end: true, tab: msg("Mes élèves") },
  { icon: "people", to: "/eleves", label: msg("Classes et suivi"), tab: msg("Classes") },
  { icon: "briefcase", to: "/offres", label: msg("Offres"), tab: msg("Offres") },
  { icon: "paper", to: "/contrats", label: msg("Contrats et stages"), tab: msg("Contrats") },
  { icon: "building", to: "/profil", label: msg("Mon école"), tab: msg("Mon école") },
  { icon: "calendar", to: "/rencontres", label: msg("Forums et rencontres"), more: true },
  { icon: "chart", to: "/bilan", label: msg("Bilan"), more: true },
  { icon: "share", to: "/recommander", label: msg("Recommander"), more: true },
  HELP,
];

/** While an analysis runs the figures move quickly; otherwise once a minute is enough. */
export function useWorkspace() {
  return useQuery({
    queryKey: ["workspace"],
    queryFn: () => get<Workspace>("/me/workspace"),
    refetchInterval: (query) => (isActive(query.state.data?.latest_job) ? 4000 : 60_000),
  });
}

/** Where a candidate is told why the AI is still closed. */
const AI_PAGES = ["/", "/analyse", "/simulation"];

export function Layout() {
  const { pathname } = useLocation();
  const { data } = useWorkspace();
  const queryClient = useQueryClient();
  const analyses = data?.analyses.length;
  const status = data?.latest_job?.status;
  // A finished analysis brings new offers to the home page.
  useEffect(() => {
    if (status === "completed") queryClient.invalidateQueries({ queryKey: ["today"] });
  }, [status, analyses, queryClient]);
  const unread = useMemo(() => data && { "/support": data.support_unread ?? 0, "/messages": data.company_unread ?? 0 }, [data]);
  return <Shell nav={NAV} unread={unread} job={data?.latest_job} fresh={analyses === 0} notice={AI_PAGES.includes(pathname) ? <AiAccessCard /> : null} />;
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

function onResize(listener: () => void) {
  window.addEventListener("resize", listener);
  return () => window.removeEventListener("resize", listener);
}

/** Phones: the pages opened most, under the thumb. The rest is in the menu at the top. */
function TabBar({ items, place, unread }: { items: NavItem[]; place?: NavItem; unread?: Record<string, number> }) {
  const at = items.findIndex((item) => item === place);
  return (
    <nav className="tab-bar" aria-label={t("Raccourcis")} style={{ "--count": items.length, "--at": Math.max(at, 0) } as React.CSSProperties}>
      <span className="tab-bar-mark" hidden={at < 0} />
      {items.map((item) => (
        <Link key={item.to} to={item.to} aria-current={item === place ? "page" : undefined}>
          <span className="tab-bar-icon">
            <Icon name={item.icon} size={22} />
            {unread && unread[item.to] > 0 ? (
              <span className="badge" key={unread[item.to]}>
                {unread[item.to]}
              </span>
            ) : null}
          </span>
          {t(item.tab ?? item.label)}
        </Link>
      ))}
    </nav>
  );
}

interface ShellProps {
  nav: NavItem[];
  unread?: Record<string, number>;
  job?: AnalysisJob | null;
  /** Shown instead of the photo of the user. */
  logo?: ReactNode;
  /** Nothing done yet with this account: the guided tour opens. */
  fresh?: boolean;
  /** Above the page. */
  notice?: ReactNode;
}

function Shell({ nav: entries, unread, job, logo, fresh = false, notice }: ShellProps) {
  const { user, logout } = useAuth();
  const { pathname } = useLocation();
  const closed = useClosedFeatures();
  const nav = useMemo(() => entries.filter((item) => !closedPage(closed, item.to)), [entries, closed]);
  const shut = closedPage(closed, pathname);
  const total = Object.values(unread ?? {}).reduce((sum, count) => sum + count, 0);
  const photo = useProfilePhoto(["company", "school"].includes(user?.account_type ?? "") ? undefined : user?.id); // they have no photo
  const [menuOpen, setMenuOpen] = useState(false); // phones only
  const tour = useTour(user?.id, fresh);
  const phone = useSyncExternalStore(onResize, isPhone);
  // The new page comes from below when its entry is lower in the menu, from above otherwise.
  // « Toutes les offres » is a part of « Offres des entreprises ».
  const current = pathname.startsWith("/emplois") ? "/offres" : pathname;
  const place = nav.findIndex((item) => (item.end ? current === item.to : current.startsWith(item.to)));
  const [travel, setTravel] = useState({ place, down: true });
  if (travel.place !== place) setTravel({ place, down: place > travel.place });
  const [more, setMore] = useState(false);
  const here = nav.at(place)?.more && place >= 0; // the page on the screen is never hidden from the menu
  const wide = more || Boolean(here);
  const marker = useMarker(`${pathname} ${wide}`, nav.length);

  const entry = (item: NavItem) => (
    <Link
      key={item.to}
      to={item.to}
      className={`nav-link ${item === nav[place] ? "active" : ""}`}
      aria-current={item === nav[place] ? "page" : undefined}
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
  );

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
          {nav.filter((item) => !item.more && item !== HELP).map(entry)}
          <div className={`nav-more ${wide ? "nav-more-open" : ""}`} id="menu-more" inert={!wide}>
            <div>{nav.filter((item) => item.more).map(entry)}</div>
          </div>
          {here ? null : (
            <button type="button" className="nav-link nav-more-button" aria-expanded={wide} aria-controls="menu-more" onClick={() => setMore(!more)}>
              <Icon name="more" />
              <span className="nav-label">{more ? t("Voir moins") : t("Voir plus")}</span>
            </button>
          )}
          {nav.includes(HELP) ? entry(HELP) : null}
        </nav>
        <div className="sidebar-user">
          {logo ?? <Avatar url={photo} name={user?.full_name ?? ""} size={36} />}
          <span>{user?.full_name}</span>
        </div>
        <ThemeButton inMenu />
        <MotionButton inMenu />
        <button type="button" className="nav-link nav-foot" onClick={logout}>
          <Icon name="exit" />
          {t("Se déconnecter")}
        </button>
        <LegalLinks />
      </aside>
      <main className="content" id="main" tabIndex={-1}>
        {notice}
        <div className={`route ${travel.down ? "" : "route-up"}`} key={pathname}>
          <PageArrival>
            {shut ? <ClosedPage feature={shut} /> : <Outlet />}
          </PageArrival>
        </div>
      </main>
      {phone ? <TabBar items={nav.filter((item) => item.tab)} place={nav[place]} unread={unread} /> : null}
      <Notices unread={unread} job={job} />
      {tour.open ? <Tour company={user?.account_type === "company"} onMenu={setMenuOpen} onClose={tour.close} /> : null}
    </div>
  );
}
