import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useLocation } from "react-router-dom";
import { post } from "../api/client";
import type { ParentRequest } from "../api/minors";
import { AuthLayout } from "../components/AuthLayout";
import { Alert, Button, Checkbox, Field, Loading, TextInput } from "../components/ui";
import { t } from "../i18n";
import { formatDate } from "../lib/format";

/** Opened by a parent from the e-mail, without an account. After a change of the text: TEXT_VERSION in services/minors.py. */
export function ParentalConsentPage() {
  const token = useLocation().hash.slice(1);
  const key = ["parental-consent", token];
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [sure, setSure] = useState(false);
  const { data, error, isLoading } = useQuery({
    queryKey: key,
    queryFn: () => post<ParentRequest>("/parental-consent/read", { token }),
    refetchOnWindowFocus: false,
    retry: false,
  });
  const answer = useMutation({
    mutationFn: (agree: boolean) => post<ParentRequest>("/parental-consent/answer", { token, agree, parent_name: agree ? name : "" }),
    onSuccess: (request) => {
      queryClient.setQueryData(key, request);
      setSure(false);
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    answer.mutate(true);
  }

  if (isLoading) return <Loading />;
  if (!data) {
    return (
      <AuthLayout title={t("Accord d'un parent")}>
        <Alert>{error instanceof Error ? error.message : t("Chargement impossible.")}</Alert>
      </AuthLayout>
    );
  }
  const child = data.child;
  return (
    <AuthLayout title={t("Accord d'un parent")} subtitle={t("{name} cherche un stage, une alternance ou un emploi, et a moins de 18 ans.", { name: child })}>
      {data.state === "granted" ? (
        <div className="stack">
          <Alert kind="success">
            {t("Merci {parent}. Votre accord est enregistré depuis le {date} : l'intelligence artificielle est ouverte pour {name}.", {
              parent: data.parent_name,
              date: formatDate(data.granted_at),
              name: child,
            })}
          </Alert>
          <p>{t("Vous pouvez retirer votre accord ici à tout moment. L'intelligence artificielle se ferme aussitôt.")}</p>
        </div>
      ) : null}
      {data.state === "refused" ? <Alert kind="info">{t("Votre refus est enregistré. Rien de ce que {name} écrit n'est envoyé à une intelligence artificielle.", { name: child })}</Alert> : null}
      {data.state === "withdrawn" ? <Alert kind="info">{t("Votre accord est retiré. L'intelligence artificielle est fermée pour {name}.", { name: child })}</Alert> : null}

      <div className="privacy">
        <h2>{t("Ce que vous acceptez")}</h2>
        <ul>
          <li>{t("Une intelligence artificielle lit le CV et le profil de {name}, compare les offres, aide à écrire des lettres et prépare aux entretiens.", { name: child })}</li>
          <li>{t("Elle peut se tromper. {name} relit tout, et rien n'est envoyé à une entreprise sans son action.", { name: child })}</li>
        </ul>
        <h2>{t("Où vont ces données")}</h2>
        <ul>
          <li>{t("Elles sont envoyées à Mistral, une entreprise française, et à aucune autre intelligence artificielle.")}</li>
          <li>{t("Mistral les héberge par défaut dans l'Union européenne et les garde 30 jours au plus, pour repérer les abus.")}</li>
          <li>{data.ai_training ? t("Mistral peut s'en servir pour améliorer ses modèles.") : t("Mistral ne s'en sert pas pour entraîner ses modèles.")}</li>
        </ul>
        <h2>{t("Vos droits")}</h2>
        <ul>
          <li>{t("Vous pouvez refuser : {name} garde son compte et peut chercher des offres et postuler sans intelligence artificielle.", { name: child })}</li>
          <li>{t("Vous pouvez retirer votre accord quand vous voulez, avec le lien de votre e-mail. Il prend fin de lui-même à ses 18 ans.")}</li>
          <li>{t("Nous gardons votre nom, votre e-mail et la date de votre réponse, comme preuve, jusqu'à un an environ après ses 18 ans ou la suppression du compte.")}</li>
        </ul>
      </div>

      {data.state === "granted" ? (
        <Button type="button" variant="danger" busy={answer.isPending} onClick={() => answer.mutate(false)}>
          {t("Retirer mon accord")}
        </Button>
      ) : (
        <form className="stack" onSubmit={submit}>
          <Field label={t("Votre nom complet")}>
            <TextInput required minLength={2} maxLength={120} autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <Checkbox
            required
            label={t("Je suis majeur et j'ai l'autorité parentale sur {name}. J'accepte cette utilisation de l'intelligence artificielle.", { name: child })}
            checked={sure}
            onChange={(e) => setSure(e.target.checked)}
          />
          <Button type="submit" busy={answer.isPending}>
            {t("Donner mon accord")}
          </Button>
          {data.state === "waiting" ? (
            <Button type="button" variant="secondary" busy={answer.isPending} onClick={() => answer.mutate(false)}>
              {t("Refuser")}
            </Button>
          ) : null}
        </form>
      )}
      <Alert>{answer.error?.message}</Alert>
      <div className="auth-links">
        <Link to="/confidentialite">{t("Comment les données sont utilisées")}</Link>
        <Link to="/mentions-legales">{t("Mentions légales")}</Link>
      </div>
    </AuthLayout>
  );
}
