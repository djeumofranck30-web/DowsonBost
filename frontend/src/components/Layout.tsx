import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { get } from "../api/client";
import type { Workspace } from "../api/types";
import { Avatar, useProfilePhoto } from "./ProfilePhoto";
import { useAuth } from "../auth/AuthContext";
import { msg, t } from "../i18n";

const NAV = [
  { to: "/", label: msg("Accueil"), end: true },
  { to: "/analyse", label: msg("Analyse de CV") },
  { to: "/candidatures", label: msg("Candidatures") },
  { to: "/alertes", label: msg("Alertes") },
  { to: "/support", label: msg("Support") },
  { to: "/profil", label: msg("Profil") },
];

export function useWorkspace() {
  return useQuery({ queryKey: ["workspace"], queryFn: () => get<Workspace>("/me/workspace") });
}

export function Layout() {
  const { user, logout } = useAuth();
  const workspace = useWorkspace();
  const unread = workspace.data?.support_unread ?? 0;
  const photo = useProfilePhoto(user?.id);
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
          {!menuOpen && unread > 0 ? <span className="badge">{unread}</span> : null}
        </button>
        <div className="sidebar-user">
          <Avatar url={photo} name={user?.full_name ?? ""} size={32} />
          <span>{user?.full_name}</span>
        </div>
        <nav>
          {NAV.map((item) => (
            <NavLink key={item.to} to={item.to} end={item.end} className="nav-link" onClick={() => setMenuOpen(false)}>
              {t(item.label)}
              {item.to === "/support" && unread > 0 ? <span className="badge">{unread}</span> : null}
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
