import { useMutation } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { post } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { msg, rich, t } from "../i18n";
import { Alert, Button, Checkbox, Field, Select, TextArea, TextInput } from "./ui";

/** Same list as `REASONS` in services/reports.py. */
const REASONS: Array<[value: string, label: string]> = [
  ["scam", msg("Arnaque ou fausse offre")],
  ["discrimination", msg("Discrimination")],
  ["hate", msg("Haine, menace ou harcèlement")],
  ["privacy", msg("Données personnelles publiées sans accord")],
  ["copyright", msg("Image, texte ou marque utilisés sans droit")],
  ["child_abuse", msg("Contenu sexuel impliquant un mineur")],
  ["illegal", msg("Autre contenu illégal")],
  ["rules", msg("Contraire aux règles de publication")],
];

/** Same names as `TARGETS` in services/reports.py. */
const TITLES = {
  offer: msg("Signaler cette offre"),
  company: msg("Signaler cette page"),
  school: msg("Signaler cette page"),
  message: msg("Signaler ce message"),
  post: msg("Signaler ce contenu"),
  review: msg("Signaler cet avis"),
  site_review: msg("Signaler cet avis"),
};

interface Props {
  kind: keyof typeof TITLES;
  id: number;
}

/** "Report" link under a content, and its form. Open to visitors, as the European regulation asks. */
export function ReportButton({ kind, id }: Props) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className="link-button report-link" aria-label={t(TITLES[kind])} onClick={() => setOpen(true)}>
        {["message", "post", "review", "site_review"].includes(kind) ? t("Signaler") : t(TITLES[kind])}
      </button>
      {open ? <ReportDialog kind={kind} id={id} onClose={() => setOpen(false)} /> : null}
    </>
  );
}

function ReportDialog({ kind, id, onClose }: Props & { onClose: () => void }) {
  const { user } = useAuth();
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const [reason, setReason] = useState("");
  const [details, setDetails] = useState("");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [goodFaith, setGoodFaith] = useState(false);
  const send = useMutation({
    mutationFn: () =>
      post<{ reference: string }>("/reports", { kind, target_id: String(id), reason, details, name, email, good_faith: goodFaith }),
  });
  useEffect(() => dialog.current?.showModal?.(), []);
  // The regulation lets people report this without giving their name.
  const anonymous = reason === "child_abuse";

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    send.mutate();
  }

  return (
    <dialog ref={dialog} className="report-dialog" aria-labelledby={titleId} onClose={onClose}>
      <h2 id={titleId}>{t(TITLES[kind])}</h2>
      {send.data ? (
        <div className="stack">
          <Alert kind="success">{t("Merci. Votre signalement est enregistré sous le numéro {reference}.", { reference: send.data.reference })}</Alert>
          <p>{user || email ? t("Une personne va l'examiner. Vous recevrez notre décision par e-mail.") : t("Une personne va l'examiner.")}</p>
          <div>
            <Button type="button" onClick={onClose}>
              {t("Fermer")}
            </Button>
          </div>
        </div>
      ) : (
        <form className="stack" onSubmit={onSubmit}>
          <p className="muted small">
            {rich("Une personne lira votre signalement. L'auteur ne saura pas qui l'a envoyé. {rules}", {
              rules: (
                <Link to="/regles" target="_blank">
                  {t("Lire les règles de publication")}
                </Link>
              ),
            })}
            {kind === "message" ? ` ${t("L'administrateur verra ce message, mais pas le reste de la conversation.")}` : ""}
          </p>
          <Field label={t("Quel est le problème ?")}>
            <Select required value={reason} onChange={(e) => setReason(e.target.value)}>
              <option value="" disabled>
                {t("Choisir…")}
              </option>
              {REASONS.map(([value, label]) => (
                <option key={value} value={value}>
                  {t(label)}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={t("Expliquez en quelques mots")} hint={t("Dites ce qui ne va pas, et où dans le contenu.")}>
            <TextArea required rows={4} minLength={10} maxLength={3000} value={details} onChange={(e) => setDetails(e.target.value)} />
          </Field>
          {user ? null : (
            <>
              {anonymous ? <p className="muted small">{t("Pour ce problème, le nom et l'e-mail sont facultatifs.")}</p> : null}
              <Field label={t("Votre nom")}>
                <TextInput required={!anonymous} autoComplete="name" minLength={2} maxLength={160} value={name} onChange={(e) => setName(e.target.value)} />
              </Field>
              <Field label={t("Votre e-mail")} hint={t("Pour vous envoyer notre décision.")}>
                <TextInput required={!anonymous} type="email" autoComplete="email" maxLength={254} value={email} onChange={(e) => setEmail(e.target.value)} />
              </Field>
            </>
          )}
          <Checkbox
            required
            label={t("Je suis de bonne foi : ce que j'écris est exact et complet, à ma connaissance.")}
            checked={goodFaith}
            onChange={(e) => setGoodFaith(e.target.checked)}
          />
          <p className="muted small">{t("Quelqu'un est en danger maintenant ? Appelez le 112.")}</p>
          <Alert>{send.error instanceof Error ? send.error.message : ""}</Alert>
          <div className="row">
            <Button type="submit" busy={send.isPending}>
              {t("Envoyer le signalement")}
            </Button>
            <Button type="button" variant="secondary" onClick={onClose}>
              {t("Annuler")}
            </Button>
          </div>
        </form>
      )}
    </dialog>
  );
}
