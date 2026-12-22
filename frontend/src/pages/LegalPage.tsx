import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { get } from "../api/client";
import type { LegalNotice } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { AuthLayout } from "../components/AuthLayout";
import { Alert } from "../components/ui";

export function LegalPage() {
  const { user } = useAuth();
  const { data, error } = useQuery({ queryKey: ["legal"], queryFn: () => get<LegalNotice>("/meta/legal") });

  return (
    <AuthLayout title="Mentions légales">
      <Alert>{error instanceof Error ? error.message : ""}</Alert>
      {data ? (
        <div className="privacy">
          <h2>Éditeur du site</h2>
          <p>{data.operator_name || "L'éditeur de DowsonBost"}</p>
          {data.address ? <p>Adresse : {data.address}</p> : null}
          {data.phone ? (
            <p>
              Téléphone : <a href={`tel:${data.phone.replace(/[^\d+]/g, "")}`}>{data.phone}</a>
            </p>
          ) : null}
          {data.contact_email ? (
            <p>
              E-mail : <a href={`mailto:${data.contact_email}`}>{data.contact_email}</a>
            </p>
          ) : null}
          {data.host ? (
            <>
              <h2>Hébergeur</h2>
              <p>{data.host}</p>
            </>
          ) : null}
        </div>
      ) : null}
      <div className="auth-links">
        <Link to={user ? "/" : "/connexion"}>{user ? "Retour à l'accueil" : "Retour à la connexion"}</Link>
        <Link to="/confidentialite">Vos données</Link>
      </div>
    </AuthLayout>
  );
}
