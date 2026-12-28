import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { del, get, put } from "../api/client";
import { schoolPath, type SchoolEvent } from "../api/school";
import { useAuth } from "../auth/AuthContext";
import { Empty } from "../components/Empty";
import { Alert, Button, Card, Field, Loading, TextArea } from "../components/ui";
import { t } from "../i18n";
import { formatMoment } from "../lib/format";
import { eventLength } from "./school/SchoolEventsPage";

const EVENTS = ["events"];

function EventCard({ event }: { event: SchoolEvent }) {
  const queryClient = useQueryClient();
  const { user } = useAuth();
  const company = user?.account_type === "company";
  const [message, setMessage] = useState(event.message ?? "");
  const [open, setOpen] = useState(false);
  const change = useMutation({
    mutationFn: (coming: boolean) => (coming ? put(`/events/${event.id}`, { message }) : del(`/events/${event.id}`)),
    onSuccess: () => {
      setOpen(false);
      return queryClient.invalidateQueries({ queryKey: EVENTS });
    },
  });
  const blocked = event.full && !company && !event.coming;
  return (
    <article className="job">
      <div className="job-main">
        <h3>
          {event.title}
          {event.coming ? <span className="tag">{t("Vous êtes inscrit")}</span> : event.full && !company ? <span className="tag tag-warn">{t("Complet")}</span> : null}
        </h3>
        <p className="muted">{[formatMoment(event.starts_at), eventLength(event.duration), event.place].join(" · ")}</p>
        <p>
          <Link to={schoolPath({ id: event.school_id, name: event.school })}>{event.school}</Link>
          {event.firms ? ` · ${t("entreprises présentes : {count}", { count: event.firms })}` : ""}
        </p>
      </div>
      {event.description ? <p className="pre">{event.description}</p> : null}
      {open ? (
        <div className="confirm stack">
          <p>
            {company
              ? t("{school} verra le nom de votre entreprise, votre nom, votre e-mail et votre téléphone.", { school: event.school })
              : t("{school} verra votre nom sur la liste des inscrits, et rien d'autre.", { school: event.school })}
          </p>
          {company ? (
            <Field label={t("Votre message à l'école (facultatif)")} hint={t("Les métiers que vous présentez, ce dont vous avez besoin.")}>
              <TextArea rows={2} maxLength={500} value={message} onChange={(e) => setMessage(e.target.value)} />
            </Field>
          ) : null}
          <div className="row">
            <Button type="button" busy={change.isPending} onClick={() => change.mutate(true)}>
              {t("Confirmer mon inscription")}
            </Button>
            <Button type="button" variant="secondary" onClick={() => setOpen(false)}>
              {t("Annuler")}
            </Button>
          </div>
        </div>
      ) : user?.company_role === "read" ? null : (
        <div className="row links">
          {event.coming ? (
            <button type="button" className="link-button" disabled={change.isPending} onClick={() => change.mutate(false)}>
              {t("Me désinscrire")}
            </button>
          ) : blocked ? null : (
            <Button type="button" className="btn btn-primary btn-small" onClick={() => setOpen(true)}>
              {t("Je participe")}
            </Button>
          )}
        </div>
      )}
      <Alert>{change.error instanceof Error ? change.error.message : ""}</Alert>
    </article>
  );
}

/** Forums and meetings of the schools, for the candidates and the companies. */
export function EventsPage() {
  const { data, isLoading, error } = useQuery({ queryKey: EVENTS, queryFn: () => get<{ events: SchoolEvent[] }>("/events").then((r) => r.events) });
  const company = useAuth().user?.account_type === "company";
  if (isLoading) return <Loading />;
  return (
    <div className="page">
      <h1>{t("Forums et rencontres")}</h1>
      <p className="muted">
        {company ? t("Rencontrez les élèves des écoles et des CFA de votre pays, et présentez vos métiers.") : t("Rencontrez des entreprises en personne ou en visio, avec les écoles et les CFA.")}
      </p>
      <Alert>{error instanceof Error ? error.message : ""}</Alert>
      {data?.length === 0 ? (
        <Card>
          <Empty picture="people" title={t("Aucune rencontre prévue pour le moment.")}>
            <p className="muted">{t("Les prochaines dates des écoles apparaîtront ici.")}</p>
          </Empty>
        </Card>
      ) : null}
      <div className="jobs">
        {data?.map((event) => (
          <EventCard key={event.id} event={event} />
        ))}
      </div>
    </div>
  );
}
