import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { API_BASE, del, get, post, put } from "../../api/client";
import { Alert, Button, Field, FoldCard, TextInput } from "../../components/ui";
import { t } from "../../i18n";
import { formatDate } from "../../lib/format";

interface SoftwareLink {
  keys: Array<{ id: number; name: string; hint: string; created_at: string; last_used_at: string }>;
  webhook: { url: string; secret: string; last_status: string | number; last_at: string } | null;
}

const LINK = ["company", "software"];

const EXAMPLE = (base: string, key: string) => `curl ${base}/v1/applications?since=2027-01-01 \\
  -H "Authorization: Bearer <${key}>"

curl -X POST ${base}/v1/offers \\
  -H "Authorization: Bearer <${key}>" \\
  -H "Content-Type: application/json" \\
  -d '{"external_id": "REF-1", "title": "…", "description": "…", "contract_type": "CDI", "country": "France",
       "city": "Lyon", "required_skills": ["…"], "status": "published"}'`;

/** Keys and address for the recruitment software of the company. Only its owner sees it. */
export function SoftwareCard() {
  const queryClient = useQueryClient();
  const { data, error } = useQuery({ queryKey: LINK, queryFn: () => get<SoftwareLink>("/company/software") });
  const refresh = () => queryClient.invalidateQueries({ queryKey: LINK });
  const [name, setName] = useState("");
  const [url, setUrl] = useState<string | null>(null);
  const create = useMutation({
    mutationFn: () => post<{ key: string }>("/company/software/keys", { name }),
    onSuccess: () => {
      setName("");
      return refresh();
    },
  });
  const remove = useMutation({ mutationFn: (id: number) => del(`/company/software/keys/${id}`), onSuccess: refresh });
  const store = (link: SoftwareLink) => queryClient.setQueryData(LINK, link);
  const save = useMutation({ mutationFn: () => put<SoftwareLink>("/company/software/webhook", { url: url ?? "" }), onSuccess: store });
  const test = useMutation({ mutationFn: () => post<SoftwareLink>("/company/software/webhook/test"), onSuccess: store });
  const base = new URL(API_BASE, window.location.origin).href;
  const problem = [error, create.error, remove.error, save.error, test.error].find(Boolean);
  const hook = data?.webhook;
  return (
    <FoldCard title={t("Lien avec votre logiciel de recrutement")} summary={t("Envoyer vos offres et recevoir les candidatures automatiquement")}>
      <div className="stack">
        <p>{t("Une clé permet à votre logiciel de publier vos offres, de lire les candidatures et leurs CV, et de changer leur étape. Donnez ces informations à la personne ou au prestataire qui s'en occupe.")}</p>
        <Alert>{problem instanceof Error ? problem.message : ""}</Alert>
        <h3>{t("Clés d'accès")}</h3>
        <ul className="team">
          {data?.keys.map((key) => (
            <li className="app-row" key={key.id}>
              <div className="app-main">
                <h3>{key.name}</h3>
                <p className="muted small">
                  <code>{key.hint}</code> · {key.last_used_at ? t("utilisée le {date}", { date: formatDate(key.last_used_at) }) : t("jamais utilisée")}
                </p>
              </div>
              <button type="button" className="link-button" disabled={remove.isPending} aria-label={t("Supprimer la clé {name}", { name: key.name })} onClick={() => remove.mutate(key.id)}>
                {t("Supprimer")}
              </button>
            </li>
          ))}
        </ul>
        {create.data ? (
          <Alert kind="success">
            <p>{t("Voici votre clé. Copiez-la maintenant : elle ne sera plus affichée.")}</p>
            <code className="team-link">{create.data.key}</code>
          </Alert>
        ) : null}
        <form
          className="stack"
          onSubmit={(event: FormEvent) => {
            event.preventDefault();
            create.mutate();
          }}
        >
          <Field label={t("Nom de la clé")} hint={t("Pour la reconnaître : le nom du logiciel, par exemple.")}>
            <TextInput required maxLength={60} value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <div>
            <Button type="submit" variant="secondary" busy={create.isPending}>
              {t("Créer une clé")}
            </Button>
          </div>
        </form>
        <h3>{t("Être prévenu à chaque candidature")}</h3>
        <form
          className="stack"
          onSubmit={(event: FormEvent) => {
            event.preventDefault();
            save.mutate();
          }}
        >
          <Field label={t("Adresse à appeler (facultatif)")} hint={t("DowsonBost appelle cette adresse quand une candidature arrive ou change. Laissez vide pour arrêter.")}>
            <TextInput type="url" placeholder="https://" maxLength={500} value={url ?? hook?.url ?? ""} onChange={(e) => setUrl(e.target.value)} />
          </Field>
          <div className="row">
            <Button type="submit" variant="secondary" busy={save.isPending} disabled={url === null}>
              {t("Enregistrer")}
            </Button>
            {hook ? (
              <Button type="button" variant="secondary" busy={test.isPending} onClick={() => test.mutate()}>
                {t("Faire un essai")}
              </Button>
            ) : null}
          </div>
        </form>
        {hook ? (
          <p className="muted small">
            {t("Secret pour vérifier la signature :")} <code className="team-link">{hook.secret}</code>
            {hook.last_at ? ` · ${t("dernier appel le {date} : {status}", { date: formatDate(hook.last_at), status: String(hook.last_status) })}` : ""}
          </p>
        ) : null}
        <details>
          <summary>{t("Exemples pour le développeur")}</summary>
          <pre className="code" tabIndex={0}>{EXAMPLE(base, t("votre clé"))}</pre>
          <p className="muted small">
            {t("Adresses : {list}. Chaque appel reçu porte une signature HMAC SHA-256 du contenu dans X-DowsonBost-Signature.", {
              list: "GET, POST /v1/offers · PUT /v1/offers/{id} · GET /v1/applications · GET, PATCH /v1/applications/{id} · GET /v1/applications/{id}/cv",
            })}
          </p>
        </details>
      </div>
    </FoldCard>
  );
}
