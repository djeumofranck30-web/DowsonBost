import { Link } from "react-router-dom";
import type { AgendaItem } from "../api/company";
import { t } from "../i18n";
import { agendaEvent } from "../lib/calendar";
import { formatMoment } from "../lib/format";
import { Icon } from "./Icon";
import { AddToCalendar, CalendarNote, Practical } from "./Interview";
import { Card } from "./ui";

/** Every interview of the company in one place, whatever the offer. */
export function CompanyAgenda({ agenda }: { agenda: AgendaItem[] }) {
  if (!agenda.length) return null;
  return (
    <Card title={t("Vos entretiens")}>
      <ul className="week-tasks">
        {agenda.map((item) => {
          const { id, interview, candidate, title, offer_id } = item;
          const planned = interview.status === "accepted";
          const action = planned ? t("Voir la candidature") : t("Proposer d'autres dates");
          return (
            <li key={id}>
              <Icon name={planned ? "clock" : "replay"} />
              <div>
                <strong>{planned ? formatMoment(interview.starts_at!) : t("Le candidat n'est pas disponible à ces dates")}</strong>
                <span>
                  {candidate} · {title}
                </span>
                {planned ? <Practical interview={interview} /> : null}
                {interview.answer ? <p className="pre small">{t("Message du candidat : {text}", { text: interview.answer })}</p> : null}
                <AddToCalendar event={agendaEvent(item)} />
              </div>
              <Link className="btn btn-secondary btn-small" to={`/offres/${offer_id}`} aria-label={`${action} : ${candidate}`}>
                {action}
              </Link>
            </li>
          );
        })}
      </ul>
      {agenda.some((item) => item.interview.status === "accepted") ? <CalendarNote /> : null}
    </Card>
  );
}
