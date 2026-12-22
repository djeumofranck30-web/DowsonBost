import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { get } from "../api/client";
import { useCompanyHome } from "../api/company";
import type { Workspace } from "../api/types";
import { Avatar, useProfilePhoto } from "./ProfilePhoto";
import { useAuth } from "../auth/AuthContext";
import { msg, t } from "../i18n";

const NAV = [
  { to: "/", label: msg("Accueil"), end: true },
  { to: "/analyse", label: msg("Analyse de CV") },
  { to: "/offres", label: msg("Offres des entreprises") },
  { to: "/candidatures", label: msg("Candidatures") },
  { to: "/alertes", label: msg("Alertes") },
  { to: "/messages", label: msg("Messages") },
  { to: "/support", label: msg("Support") },
  { to: "/profil", label: msg("Profil") },
];

const COMPANY_NAV = [
  { to: "/", label: msg("Mes offres"), end: true },
  { to: "/candidats", label: msg("Rechercher des candidats") },
  { to: "/messages", label: msg("Messages") },
  { to: "/support", label: msg("Administrateur") },
  { to: "/profil", label: msg("Mon entreprise") },
];

export function useWorkspace() {
  return useQuery({ queryKey: ["workspace"], queryFn: () => get<Workspace>("/me/workspace") });
}

export function Layout() {
  const { data } = useWorkspace();
  return <Shell nav={NAV} unread={{ "/support": data?.support_unread ?? 0, "/messages": data?.company_unread ?? 0 }} />;
}

export function CompanyLayout() {
  const { data } = useCompanyHome();
  return <Shell nav={COMPANY_NAV} unread={{ "/support": data?.support_unread ?? 0, "/messages": data?.unread ?? 0 }} />;
}

function Shell({ nav, unread }: { nav: typeof NAV; unread: Record<string, number> }) {
  const { user, logout } = useAuth();
  const total = Object.values(unread).reduce((sum, count) => sum + count, 0);
  const photo = useProfilePhoto(user?.account_type === "company" ? undefined : user?.id); // companies have no photo
  const [menuOpen, setMenuOpen] = useState(false); // phones only

  return (
    <div className="shell">
      <aside className={`sidebar ${menuOpen ? "menu-open" : ""}`}>
        <div className="brand">DowsonBost</div>
        <button
          type="button"
          className="nav-link menu-toggle"
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen((open) => !open)}
        >
          {menuOpen ? t("Fermer") : t("Menu")}
          {!menuOpen && total > 0 ? <span className="badge">{total}</span> : null}
        </button>
        <div className="sidebar-user">
          <Avatar url={photo} name={user?.full_name ?? ""} size={32} />
          <span>{user?.full_name}</span>
        </div>
        <nav>
          {nav.map((item) => (
            <NavLink key={item.to} to={item.to} end={item.end} className="nav-link" onClick={() => setMenuOpen(false)}>
              {t(item.label)}
              {unread[item.to] > 0 ? <span className="badge">{unread[item.to]}</span> : null}
            </NavLink>
          ))}
        </nav>
        <button type="button" className="nav-link nav-logout" onClick={logout}>
          {t("Se déconnecter")}
        </button>
      </aside>
      <main className="content">
        <Outlet />
      </main>
    </div>
  );
}
