import { Link } from "react-router-dom";
import type { ClosedFeature } from "../api/types";
import { t } from "../i18n";
import { formatDate } from "../lib/format";
import { Card } from "./ui";

/** In place of a page that the administrators closed for a while. */
export function ClosedPage({ feature, visitor = false }: { feature: ClosedFeature; visitor?: boolean }) {
  return (
    <div className="page">
      <h1>{t("Cette page est fermée pour le moment")}</h1>
      <Card>
        <div className="closed">
          <svg viewBox="0 0 200 130" width="200" height="130" aria-hidden="true">
            <path className="empty-steps" d="M10 124h180v6H10z" />
            <path className="empty-shade" d="M60 124V60h10v64zM130 124V60h10v64z" />
            <g className="closed-sign">
              <path className="empty-line" d="M100 12 66 44M100 12l34 32" />
              <rect className="empty-sun" x="40" y="42" width="120" height="42" rx="9" />
              <path className="empty-main" d="M58 42h18L58 84H40zM98 42h18L98 84H80zM138 42h18l-18 42h-18z" />
            </g>
          </svg>
          <p>{feature.message || t("Nous y travaillons. Rien n'est effacé : vous retrouverez tout à son retour.")}</p>
          {feature.until ? <p className="muted">{t("Retour prévu le {date}.", { date: formatDate(feature.until) })}</p> : null}
          <Link className="btn btn-primary" to="/">
            {t("Revenir à l'accueil")}
          </Link>
          {visitor ? null : <Link to="/support">{t("Écrire à l'équipe")}</Link>}
        </div>
      </Card>
    </div>
  );
}
