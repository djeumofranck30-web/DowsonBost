import { useEffect, useId, useState } from "react";
import { recommendationPath, useRecommendations, type OrganisationKind, type RecommendationHome } from "../api/recommendations";
import { useAuth } from "../auth/AuthContext";
import { Empty } from "../components/Empty";
import { Stats } from "../components/Stats";
import { Alert, Button, Card, Field, Loading, TextArea, TextInput } from "../components/ui";
import { msg, t } from "../i18n";
import { formatDate } from "../lib/format";

const KINDS: Record<OrganisationKind, string> = { company: msg("Une entreprise"), school: msg("Une école ou un CFA") };

/** Why the sender uses the site, then what the reader would do with it. */
const REASONS: Record<OrganisationKind, string> = {
  company: msg("Nous utilisons DowsonBost pour recruter, et nous vous le recommandons."),
  school: msg("Nous utilisons DowsonBost pour aider nos élèves à trouver un stage, une alternance ou un emploi, et nous vous le recommandons."),
};
const USES: Record<OrganisationKind, string> = {
  company: msg("Vous pouvez y déposer vos offres, rechercher des candidats, leur écrire et leur proposer des entretiens."),
  school: msg("Vous pouvez y inviter vos élèves avec un lien. Ils cherchent un stage, une alternance ou un emploi, et vous suivez combien ont trouvé."),
};

function CopyButton({ text, label, done, primary }: { text: string; label: string; done: string; primary?: boolean }) {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 2500);
    return () => clearTimeout(timer);
  }, [copied]);
  return (
    <Button
      type="button"
      variant={primary ? "primary" : "secondary"}
      onClick={() => {
        // Refused by some browsers: the text is still in the field, to copy by hand.
        navigator.clipboard?.writeText(text).then(() => setCopied(true), () => undefined);
      }}
    >
      <span aria-live="polite">{copied ? done : label}</span>
    </Button>
  );
}

function MessageCard({ home }: { home: RecommendationHome }) {
  const sender = useAuth().user?.full_name ?? "";
  const label = useId();
  const [target, setTarget] = useState<OrganisationKind>("company");
  const link = `${window.location.origin}${recommendationPath(home.code)}`;
  const write = (kind: OrganisationKind) =>
    [
      t("Bonjour,"),
      `${t(REASONS[home.kind])} ${t(USES[kind])}`,
      t("Pour créer votre espace : {link}", { link }),
      [t("Cordialement,"), sender, home.name].filter(Boolean).join("\n"),
    ].join("\n\n");
  const [message, setMessage] = useState(() => write("company"));
  const subject = t("{name} vous recommande DowsonBost", { name: home.name });
  return (
    <Card title={t("Envoyer votre recommandation")}>
      <div className="stack">
        <div>
          <p id={label}>
            <strong>{t("À qui voulez-vous écrire ?")}</strong>
          </p>
          <div className="switch" role="group" aria-labelledby={label}>
            {(["company", "school"] as const).map((kind) => (
              <button
                key={kind}
                type="button"
                aria-pressed={target === kind}
                onClick={() => {
                  if (kind === target) return;
                  setTarget(kind);
                  setMessage(write(kind));
                }}
              >
                {t(KINDS[kind])}
              </button>
            ))}
          </div>
        </div>
        <Field label={t("Votre message")} hint={t("Changez-le comme vous voulez. Il part de votre messagerie : DowsonBost n'écrit à personne à votre place.")}>
          <TextArea rows={11} value={message} onChange={(event) => setMessage(event.target.value)} />
        </Field>
        <div className="row">
          <a className="btn btn-primary" href={`mailto:?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(message)}`}>
            {t("Ouvrir dans ma messagerie")}
          </a>
          <a className="btn btn-secondary" href={`https://wa.me/?text=${encodeURIComponent(message)}`} target="_blank" rel="noopener noreferrer">
            {t("Ouvrir WhatsApp")} ↗
          </a>
          <CopyButton text={message} label={t("Copier le message")} done={t("Message copié")} />
        </div>
        <Field label={t("Votre lien seul")}>
          <TextInput readOnly value={link} onFocus={(event) => event.target.select()} />
        </Field>
        <div>
          <CopyButton text={link} label={t("Copier le lien")} done={t("Lien copié")} />
        </div>
      </div>
    </Card>
  );
}

/** A company or a school recommends the site to others, and sees which ones came. */
export function RecommendPage() {
  const { data, isLoading, error } = useRecommendations();
  if (isLoading) return <Loading />;
  if (!data) return <Alert>{error instanceof Error ? error.message : t("Chargement impossible.")}</Alert>;
  const { recommended } = data;
  return (
    <div className="page">
      <h1>{t("Recommander DowsonBost")}</h1>
      <p className="muted">
        {t("Plus il y a d'entreprises et d'écoles, plus les élèves trouvent d'offres et plus les entreprises trouvent de candidats.")}
      </p>
      {recommended.length ? (
        <Stats
          items={[
            { icon: "building", value: recommended.length, label: t("inscrites grâce à vous") },
            { icon: "check", value: recommended.filter((one) => one.approved).length, label: t("comptes validés") },
          ]}
        />
      ) : null}
      {data.code ? (
        <MessageCard home={data} />
      ) : (
        <Alert kind="info">{t("Votre lien apparaîtra ici dès que l'administrateur aura validé votre compte.")}</Alert>
      )}
      <Card title={t("Vos recommandations")}>
        {recommended.length === 0 ? (
          <Empty picture="people" title={t("Personne n'est encore venu avec votre lien.")}>
            <p className="muted">{t("Les entreprises et les écoles inscrites grâce à vous apparaîtront ici.")}</p>
          </Empty>
        ) : (
          <ul className="team students">
            {recommended.map((one) => (
              <li className="app-row" key={`${one.name} ${one.created_at}`}>
                <div>
                  <h3>{one.name}</h3>
                  <p className="muted small">
                    {one.kind === "school" ? t("École ou CFA") : t("Entreprise")} · {t("inscription le {date}", { date: formatDate(one.created_at, false) })}
                  </p>
                </div>
                <span className={`tag tag-flat ${one.approved ? "" : "tag-warn"}`}>{one.approved ? t("Compte validé") : t("Pas encore validé")}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
