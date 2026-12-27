import { Link } from "react-router-dom";
import { useRecommender } from "../api/recommendations";
import { t } from "../i18n";
import { Alert, Card } from "./ui";

/** On the home page of a company or a school, once approved. */
export function RecommendInvite() {
  return (
    <Card title={t("Recommander DowsonBost")}>
      <div className="next-offer">
        <p>{t("Vous connaissez une entreprise ou une école à qui ce site rendrait service ? Envoyez-lui votre lien.")}</p>
        <Link className="btn btn-secondary" to="/recommander">
          {t("Recommander")}
        </Link>
      </div>
    </Card>
  );
}

/** On the sign-up of a company or a school that followed a recommendation. */
export function RecommendedBy({ code }: { code: string }) {
  const { data } = useRecommender(code);
  if (!data) return null;
  return (
    <Alert kind="info">
      {t("Recommandé par {name}, qui verra le nom de votre organisation, la date de son inscription et si son compte est validé.", { name: data.name })}
    </Alert>
  );
}
