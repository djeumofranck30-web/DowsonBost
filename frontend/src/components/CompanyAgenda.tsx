import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { patch } from "../api/client";
import type { AgendaItem } from "../api/company";
import { t } from "../i18n";
import { agendaEvent } from "../lib/calendar";
import { formatMoment } from "../lib/format";
import { FinishOffer } from "./FinishOffer";
import { Icon } from "./Icon";
import { useReadOnly } from "../auth/readOnly";
import { AddToCalendar, CalendarNote, Practical, ProposalForm } from "./Interview";
import { Alert, Button, Card } from "./ui";

type Decision = "hired" | "rejected";
type Step = Decision | "dates";

/** What comes next for one candidate. An e-mail leaves with each decision, so it is asked twice. */
function NextStep({ item, onHired }: { item: AgendaItem; onHired: (item: AgendaItem) => void }) {
  const { id, candidate, over } = item;
  const queryClient = useQueryClient();
  const [open, setOpen] = useState<Step | null>(null);
  const decide = useMutation({
    mutationFn: (status: Decision) => patch(`/company/applications/${id}`, { status }),
    onSuccess: async (_, status) => {
      if (status === "hired") onHired(item);
      await queryClient.invalidateQueries({ queryKey: ["company"] });
    },
  });
  if (open === "dates") return <ProposalForm application={item} onDone={() => setOpen(null)} />;
  if (open) {
    return (
      <div className="confirm stack">
        <p>
          <strong>{open === "hired" ? t("Recruter {name} ?", { name: candidate }) : t("Refuser {name} ?", { name: candidate })}</strong>
        </p>
        <p>{t("Le candidat est prévenu tout de suite.")}</p>
        <div className="row">
          <Button type="button" variant={open === "hired" ? "primary" : "danger"} busy={decide.isPending} onClick={() => decide.mutate(open)}>
            {t("Confirmer")}
          </Button>
          <Button type="button" variant="secondary" disabled={decide.isPending} onClick={() => setOpen(null)}>
            {t("Annuler")}
          </Button>
        </div>
        <Alert>{decide.error instanceof Error ? decide.error.message : ""}</Alert>
      </div>
    );
  }
  const choice = (next: Step, label: string) => (
    <button type="button" className={`btn btn-small ${next === "hired" ? "btn-primary" : "btn-secondary"}`} aria-label={`${label} : ${candidate}`} onClick={() => setOpen(next)}>
      {label}
    </button>
  );
  return (
    <div className="row links">
      {over ? choice("hired", t("Recruter")) : null}
      {choice("dates", over ? t("Revoir le candidat") : t("Proposer d'autres dates"))}
      {over ? choice("rejected", t("Refuser")) : null}
    </div>
  );
}

function headline({ over, interview }: AgendaItem): string {
  if (over) return t("Comment s'est passé l'entretien ?");
  return interview.status === "accepted" ? formatMoment(interview.starts_at!) : t("Le candidat n'est pas disponible à ces dates");
}

/** Every interview of the company in one place, whatever the offer, and what to do after each. */
export function CompanyAgenda({ agenda }: { agenda: AgendaItem[] }) {
  const readOnly = useReadOnly();
  const [hired, setHired] = useState<AgendaItem | null>(null);
  if (!agenda.length && !hired) return null;
  const isPlanned = ({ over, interview }: AgendaItem) => !over && interview.status === "accepted";
  return (
    <Card title={t("Vos entretiens")}>
      {hired ? (
        <div className="stack">
          <Alert kind="success">{t("C'est noté : {name} rejoint votre équipe.", { name: hired.candidate })}</Alert>
          <FinishOffer key={hired.id} offerId={hired.offer_id} />
        </div>
      ) : null}
      <ul className="week-tasks">
        {agenda.map((item) => {
          const { id, interview, candidate, title, offer_id, over } = item;
          const planned = isPlanned(item);
          return (
            <li key={id}>
              <Icon name={over ? "check" : planned ? "clock" : "replay"} />
              <div>
                <strong>{headline(item)}</strong>
                <span>
                  {candidate} · {title}
                </span>
                {over ? <p className="muted small">{formatMoment(interview.starts_at!)}</p> : null}
                {planned ? <Practical interview={interview} id={item.id} /> : null}
                {interview.answer ? <p className="pre small">{t("Message du candidat : {text}", { text: interview.answer })}</p> : null}
                {planned ? <AddToCalendar event={agendaEvent(item)} /> : readOnly ? null : <NextStep item={item} onHired={setHired} />}
              </div>
              <Link className="btn btn-secondary btn-small" to={`/offres/${offer_id}`} aria-label={`${t("Voir la candidature")} : ${candidate}`}>
                {t("Voir la candidature")}
              </Link>
            </li>
          );
        })}
      </ul>
      {agenda.some(isPlanned) ? <CalendarNote /> : null}
    </Card>
  );
}
