import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import type { Application } from "../api/company";
import { post } from "../api/client";
import { msg, t } from "../i18n";
import { prefersStill } from "../lib/motion";
import { ProposalForm } from "./Interview";
import { Alert, Button } from "./ui";

/** Same number on the server: MAX_REJECTED_TOGETHER. */
export const MAX_TOGETHER = 100;

/** Nothing was decided yet: it can still be moved, alone or with others. */
export const isOpen = ({ status }: Application) => status !== "hired" && status !== "rejected";

const hasInterview = ({ interview }: Application) => interview?.status === "proposed" || interview?.status === "accepted";

type Move = "shortlisted" | "hired" | "rejected";
type Action = Move | "interview";

/** Who each action is for, among the applications ticked. Same rules on the server. */
const CONCERNED: Record<Action, (application: Application) => boolean> = {
  shortlisted: ({ status }) => status === "received",
  interview: (application) => isOpen(application) && !hasInterview(application),
  hired: isOpen,
  rejected: isOpen,
};

const ACTIONS: Array<{ action: Action; label: string }> = [
  { action: "shortlisted", label: msg("Présélectionner ({count})") },
  { action: "interview", label: msg("Proposer un entretien ({count})") },
  { action: "hired", label: msg("Recruter ({count})") },
  { action: "rejected", label: msg("Refuser ({count})") },
];

const QUESTIONS: Record<Move, { ask: string; confirm: string; done: string }> = {
  shortlisted: {
    ask: msg("Présélectionner ces candidatures ? ({count})"),
    confirm: msg("Présélectionner et prévenir les candidats"),
    done: msg("Candidatures présélectionnées : {count}. Chaque candidat est prévenu par e-mail."),
  },
  hired: {
    ask: msg("Recruter ces candidats ? ({count})"),
    confirm: msg("Recruter et prévenir les candidats"),
    done: msg("Candidats recrutés : {count}. Chacun est prévenu par e-mail."),
  },
  rejected: {
    ask: msg("Refuser ces candidatures ? ({count})"),
    confirm: msg("Refuser et prévenir les candidats"),
    done: msg("Candidatures refusées : {count}. Chaque candidat est prévenu par e-mail."),
  },
};

interface Props {
  offerId: number;
  /** How many people the offer hires, and how many are hired already. */
  openings: number;
  hired: number;
  /** Those on the screen. */
  applications: Application[];
  chosen: number[] | null;
  onChange: (chosen: number[] | null) => void;
}

/** Moves several applications at once. Each candidate gets an e-mail, so the names are shown before. */
export function GroupActions({ offerId, openings, hired, applications, chosen, onChange }: Props) {
  const queryClient = useQueryClient();
  // What is being confirmed, and for which choice: ticking another box closes the question.
  const [asked, setAsked] = useState<{ action: Action; of: number[] } | null>(null);
  const [done, setDone] = useState("");
  const move = useMutation({
    mutationFn: async ({ action, ids }: { action: Move; ids: number[] }) => {
      if (action === "rejected") return (await post<{ rejected: number }>(`/company/offers/${offerId}/reject`, { application_ids: ids })).rejected;
      return (await post<{ moved: number }>(`/company/offers/${offerId}/move`, { application_ids: ids, status: action })).moved;
    },
    onSuccess: async (count, { action }) => {
      setDone(t(QUESTIONS[action].done, { count }));
      onChange(null);
      await queryClient.invalidateQueries({ queryKey: ["company"] });
    },
  });
  const possible = applications.filter(isOpen);
  // The bar follows the list, not the form nor the result: bring them back when they appear.
  const top = useRef<HTMLDivElement>(null);
  const planning = asked?.action === "interview" && asked.of === chosen;
  useEffect(() => {
    if (planning || done) top.current?.scrollIntoView?.({ behavior: prefersStill() ? "instant" : "smooth", block: "start" });
  }, [planning, done]);

  if (!chosen) {
    return (
      <div className="stack reject-bar" ref={top}>
        <Alert kind="success">{done}</Alert>
        {possible.length > 1 ? (
          <div>
            <Button
              type="button"
              variant="secondary"
              onClick={() => {
                move.reset();
                setDone("");
                setAsked(null);
                onChange([]);
              }}
            >
              {t("Répondre à plusieurs candidats")}
            </Button>
          </div>
        ) : null}
      </div>
    );
  }

  const selected = possible.filter((application) => chosen.includes(application.id));
  const all = possible.slice(-MAX_TOGETHER); // the best scores come first: beyond the limit, the last ones are taken
  const action = asked?.of === chosen ? asked.action : null;
  const concerned = action ? selected.filter(CONCERNED[action]) : [];
  const names = <p className="reject-names">{concerned.map((application) => application.name).join(", ")}</p>;

  if (action === "interview" && concerned.length) {
    return (
      <div className="stack reject-bar" ref={top}>
        <div className="confirm">
          <p>
            <strong>{t("Proposer un entretien à ces candidats ({count})", { count: concerned.length })}</strong>
          </p>
          {names}
          <p>{t("Tous reçoivent les mêmes dates, et plusieurs peuvent choisir la même : c'est pratique pour une rencontre en groupe.")}</p>
        </div>
        <ProposalForm
          group={{ offerId, ids: concerned.map((application) => application.id) }}
          onDone={(invited) => {
            if (invited === undefined) return setAsked(null);
            setDone(t("Entretiens proposés : {count} sur {total}. Chaque candidat invité est prévenu par e-mail.", { count: invited, total: concerned.length }));
            onChange(null);
          }}
        />
      </div>
    );
  }

  const beyond = action === "hired" && hired + concerned.length > openings;
  return (
    <div className="confirm stack reject-bar reject-choice">
      {action && action !== "interview" && concerned.length ? (
        <>
          <p>
            <strong>{t(QUESTIONS[action].ask, { count: concerned.length })}</strong>
          </p>
          {names}
          {beyond ? (
            <p>{t("Avec eux, vous dépassez le nombre de postes de l'offre : {hired} recrutés pour {total}.", { hired: hired + concerned.length, total: openings })}</p>
          ) : null}
          <p>{t("Chaque candidat reçoit aussitôt un e-mail. Un e-mail envoyé ne peut pas être repris.")}</p>
          {action !== "shortlisted" && concerned.some(hasInterview) ? <p>{t("Les entretiens prévus avec ces candidats sont annulés.")}</p> : null}
          <div className="row">
            <Button
              type="button"
              variant={action === "rejected" ? "danger" : "primary"}
              busy={move.isPending}
              onClick={() => move.mutate({ action, ids: concerned.map((application) => application.id) })}
            >
              {t(QUESTIONS[action].confirm)}
            </Button>
            <Button type="button" variant="secondary" disabled={move.isPending} onClick={() => setAsked(null)}>
              {t("Revenir au choix")}
            </Button>
          </div>
        </>
      ) : (
        <>
          <p>{t("Cochez les candidats, puis choisissez la réponse. Rien n'est envoyé avant votre confirmation.")}</p>
          <div className="row">
            {ACTIONS.map(({ action: one, label }) => {
              const count = selected.filter(CONCERNED[one]).length;
              return (
                <Button key={one} type="button" variant={one === "rejected" ? "danger" : "primary"} disabled={count === 0} onClick={() => setAsked({ action: one, of: chosen })}>
                  {t(label, { count })}
                </Button>
              );
            })}
          </div>
          <div className="row">
            <Button
              type="button"
              variant="secondary"
              disabled={all.length === 0}
              onClick={() => onChange(selected.length === all.length ? [] : all.map((application) => application.id))}
            >
              {selected.length === all.length && all.length > 0 ? t("Tout décocher") : t("Tout cocher ({count})", { count: all.length })}
            </Button>
            <Button type="button" variant="secondary" onClick={() => onChange(null)}>
              {t("Annuler")}
            </Button>
          </div>
        </>
      )}
      <Alert>{move.error instanceof Error ? move.error.message : ""}</Alert>
    </div>
  );
}
