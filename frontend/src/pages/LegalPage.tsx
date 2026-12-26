import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { get } from "../api/client";
import type { LegalNotice } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { AuthLayout } from "../components/AuthLayout";
import { Alert } from "../components/ui";
import { rich, t } from "../i18n";

export function LegalPage() {
  const { user } = useAuth();
  const { data, error } = useQuery({ queryKey: ["legal"], queryFn: () => get<LegalNotice>("/meta/legal") });

  return (
    <AuthLayout title={t("Mentions légales")}>
      <Alert>{error instanceof Error ? error.message : ""}</Alert>
      {data ? (
        <div className="privacy">
          <h2>{t("Éditeur du site")}</h2>
          <p>{data.operator_name || t("L'éditeur de DowsonBost")}</p>
          {data.address ? <p>{t("Adresse : {address}", { address: data.address })}</p> : null}
          {data.phone ? (
            <p>
              {rich("Téléphone : {phone}", {
                phone: <a href={`tel:${data.phone.replace(/[^\d+]/g, "")}`}>{data.phone}</a>,
              })}
            </p>
          ) : null}
          {data.contact_email ? (
            <p>
              {rich("E-mail : {email}", { email: <a href={`mailto:${data.contact_email}`}>{data.contact_email}</a> })}
            </p>
          ) : null}
          {data.host ? (
            <>
              <h2>{t("Hébergeur")}</h2>
              <p>{data.host}</p>
            </>
          ) : null}
        </div>
      ) : null}
      <div className="auth-links">
        <Link to={user ? "/" : "/connexion"}>{user ? t("Retour à l'accueil") : t("Retour à la connexion")}</Link>
        <Link to="/conditions">{t("Conditions d'utilisation")}</Link>
        <Link to="/regles">{t("Règles de publication")}</Link>
        <Link to="/confidentialite">{t("Vos données")}</Link>
      </div>
    </AuthLayout>
  );
}
