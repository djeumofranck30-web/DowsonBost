import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { del, get, post } from "../api/client";
import { msg, t } from "../i18n";
import { Alert, Button, Field, TextInput } from "./ui";

interface Reply {
  id: number;
  name: string;
  body: string;
}

const KEY = ["company", "replies"];
/** Same word on the server: services/company_replies.py. */
const FIRST_NAME = "{prenom}";

const COMMON = [
  { name: msg("Bien reçu"), body: msg("Bonjour {name}, merci pour votre candidature. Nous la lisons et nous revenons vers vous dans les prochains jours.") },
  { name: msg("Proposer un échange"), body: msg("Bonjour {name}, votre profil nous intéresse. Êtes-vous disponible cette semaine pour un échange de quinze minutes ? Dites-nous vos créneaux.") },
  { name: msg("Demander une précision"), body: msg("Bonjour {name}, merci pour votre candidature. Pouvez-vous nous dire à partir de quand vous êtes disponible, et ce qui vous attire dans ce poste ?") },
  { name: msg("Refus poli"), body: msg("Bonjour {name}, merci pour le temps que vous nous avez accordé. Nous avons choisi une autre candidature pour ce poste. Nous vous souhaitons une belle réussite dans vos recherches.") },
];

const firstName = (name: string) => name.trim().split(/\s+/)[0] ?? "";

/** Messages to start from, above the text of a recruiter. Nothing is sent: they read it first. */
export function ReadyReplies({ candidate, text, onPick }: { candidate: string; text: string; onPick: (text: string) => void }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState<string | null>(null);
  const first = firstName(candidate);
  const replies = useQuery({ queryKey: KEY, queryFn: () => get<{ replies: Reply[] }>("/company/replies"), enabled: open || name !== null });
  const store = (answer: { replies: Reply[] }) => queryClient.setQueryData(KEY, answer);
  const add = useMutation({
    // The name of this candidate must not go to the next one.
    mutationFn: () => post<{ replies: Reply[] }>("/company/replies", { name, body: first ? text.split(first).join(FIRST_NAME) : text }),
    onSuccess: (answer) => {
      store(answer);
      setName(null);
      setOpen(true);
    },
  });
  const remove = useMutation({ mutationFn: (id: number) => del<{ replies: Reply[] }>(`/company/replies/${id}`), onSuccess: store });
  function pick(body: string) {
    onPick(text.trim() ? `${text.trimEnd()}\n\n${body}` : body);
    setOpen(false);
  }
  const error = replies.error ?? add.error ?? remove.error;
  return (
    <div className="stack">
      <div className="row links">
        <button type="button" className="link-button" aria-expanded={open} onClick={() => setOpen((shown) => !shown)}>
          {open ? t("Masquer les réponses prêtes") : t("Choisir une réponse prête")}
        </button>
        {text.trim() && name === null ? (
          <button type="button" className="link-button" onClick={() => setName("")}>
            {t("Garder ce message pour plus tard")}
          </button>
        ) : null}
      </div>
      {open ? (
        <div className="chips">
          {COMMON.map((reply) => (
            <button key={reply.name} type="button" className="chip" onClick={() => pick(t(reply.body, { name: first }))}>
              {t(reply.name)}
            </button>
          ))}
          {(replies.data?.replies ?? []).map((reply) => (
            <span key={reply.id} className="row">
              <button type="button" className="chip chip-on" onClick={() => pick(reply.body.split(FIRST_NAME).join(first))}>
                {reply.name}
              </button>
              <button type="button" className="link-button" disabled={remove.isPending} aria-label={t("Supprimer la réponse {name}", { name: reply.name })} onClick={() => remove.mutate(reply.id)}>
                {t("Retirer")}
              </button>
            </span>
          ))}
        </div>
      ) : null}
      {name !== null ? (
        <div className="confirm stack">
          <Field label={t("Nom de cette réponse")} hint={t("Vos collègues la verront aussi. Le prénom du candidat sera remplacé à chaque fois.")}>
            <TextInput
              autoFocus
              maxLength={60}
              value={name}
              onChange={(event) => setName(event.target.value)}
              onKeyDown={(event) => {
                if (event.key !== "Enter") return;
                event.preventDefault(); // the message itself is not sent
                if (name.trim()) add.mutate();
              }}
            />
          </Field>
          <div className="row">
            <Button type="button" busy={add.isPending} disabled={!name.trim() || !text.trim()} onClick={() => add.mutate()}>
              {t("Garder")}
            </Button>
            <Button type="button" variant="secondary" onClick={() => setName(null)}>
              {t("Annuler")}
            </Button>
          </div>
        </div>
      ) : null}
      <Alert>{error instanceof Error ? error.message : ""}</Alert>
    </div>
  );
}
