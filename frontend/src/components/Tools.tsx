import { Link } from "react-router-dom";
import { msg, t } from "../i18n";
import { Icon, type IconName } from "./Icon";

const TOOLS: Array<{ to: string; icon: IconName; title: string; text: string }> = [
  { to: "/simulation", icon: "mic", title: msg("Simulation d'entretien"), text: msg("Cinq questions, puis des conseils") },
  { to: "/extension", icon: "bookmark", title: msg("Offre vue ailleurs"), text: msg("La garder ici en un clic") },
  { to: "/reconversion", icon: "trend", title: msg("Changer de métier"), text: msg("Les métiers proches du vôtre") },
  { to: "/profil?linkedin", icon: "upload", title: msg("Importer LinkedIn"), text: msg("Remplir le profil sans recopier") },
  { to: "/nouveau-poste", icon: "walk", title: msg("Nouveau poste"), text: msg("Réussir sa période d'essai") },
  { to: "/parrainage", icon: "people", title: msg("Parrainer un ami"), text: msg("Chercher à plusieurs") },
];

/** Home page: what helps beyond the search itself. */
export function Tools() {
  return (
    <section data-voice="tools">
      <h2>{t("Vos outils")}</h2>
      <ul className="tool-grid">
        {TOOLS.map(({ to, icon, title, text }, index) => (
          <li key={to} style={{ animationDelay: `${index * 60}ms` }}>
            <Link to={to}>
              <span className="tool-icon">
                <Icon name={icon} size={24} />
              </span>
              <strong>{t(title)}</strong>
              <span className="muted small">{t(text)}</span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
