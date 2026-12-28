import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { del, get, post, put } from "../../api/client";
import type { SchoolEvent } from "../../api/school";
import { Empty } from "../../components/Empty";
import { Alert, Button, Card, Checkbox, Field, Loading, Select, TextArea, TextInput } from "../../components/ui";
import { t } from "../../i18n";
import { downloadText } from "../../lib/download";
import { formatMoment } from "../../lib/format";
import { ApprovedSchool } from "./StudentsPage";

const EVENTS = ["school", "events"];
const DURATIONS = [30, 60, 90, 120, 180, 240, 480];
const message = (error: unknown) => (error instanceof Error ? error.message : "");
const local = (value: string) => {
  const date = new Date(value);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
};

/** "2 h 30" */
export function eventLength(minutes: number): string {
  if (minutes < 60) return t("{count} minutes", { count: minutes });
  return minutes % 60 ? t("{hours} h {minutes}", { hours: Math.floor(minutes / 60), minutes: minutes % 60 }) : t("{hours} h", { hours: minutes / 60 });
}

function EventForm({ event, onDone }: { event?: SchoolEvent; onDone: () => void }) {
  const queryClient = useQueryClient();
  const [value, setValue] = useState({
    title: event?.title ?? "",
    description: event?.description ?? "",
    starts_at: event ? local(event.starts_at) : "",
    duration: event?.duration ?? 120,
    place: event?.place ?? "",
    audience: event?.audience ?? "mine",
    companies: event?.companies ?? true,
    seats: event?.seats ?? 0,
  });
  const set = (change: Partial<typeof value>) => setValue((current) => ({ ...current, ...change }));
  const save = useMutation({
    mutationFn: () => {
      const body = { ...value, starts_at: new Date(value.starts_at).toISOString() };
      return event ? put(`/school/events/${event.id}`, body) : post("/school/events", body);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: EVENTS });
      onDone();
    },
  });
  return (
    <form
      className="confirm stack"
      onSubmit={(submitted: FormEvent) => {
        submitted.preventDefault();
        save.mutate();
      }}
    >
      <Field label={t("Nom de la rencontre")}>
        <TextInput required minLength={3} maxLength={160} placeholder={t("ex. Forum de l'alternance")} value={value.title} onChange={(e) => set({ title: e.target.value })} />
      </Field>
      <div className="grid-2">
        <Field label={t("Date et heure")}>
          <TextInput type="datetime-local" required value={value.starts_at} onChange={(e) => set({ starts_at: e.target.value })} />
        </Field>
        <Field label={t("Durée")}>
          <Select value={value.duration} onChange={(e) => set({ duration: Number(e.target.value) })}>
            {DURATIONS.map((minutes) => (
              <option key={minutes} value={minutes}>
                {eventLength(minutes)}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <Field label={t("Lieu ou lien de la visio")}>
        <TextInput required maxLength={300} value={value.place} onChange={(e) => set({ place: e.target.value })} />
      </Field>
      <Field label={t("Présentation")} hint={t("Le programme, les métiers, ce qu'il faut apporter.")}>
        <TextArea rows={4} maxLength={3000} value={value.description} onChange={(e) => set({ description: e.target.value })} />
      </Field>
      <div className="grid-2">
        <Field label={t("Qui peut venir ?")}>
          <Select value={value.audience} onChange={(e) => set({ audience: e.target.value as SchoolEvent["audience"] })}>
            <option value="mine">{t("Seulement nos élèves")}</option>
            <option value="all">{t("Tous les candidats de DowsonBost")}</option>
          </Select>
        </Field>
        <Field label={t("Places pour les candidats")} hint={t("0 : sans limite")}>
          <TextInput type="number" min={0} max={100000} value={value.seats} onChange={(e) => set({ seats: Number(e.target.value) || 0 })} />
        </Field>
      </div>
      <Checkbox label={t("Ouvrir aux entreprises : elles peuvent s'inscrire et vous écrire un message")} checked={value.companies} onChange={(e) => set({ companies: e.target.checked })} />
      <Alert>{message(save.error)}</Alert>
      <div className="row">
        <Button type="submit" busy={save.isPending}>
          {event ? t("Enregistrer") : t("Publier la rencontre")}
        </Button>
        <Button type="button" variant="secondary" onClick={onDone}>
          {t("Annuler")}
        </Button>
      </div>
    </form>
  );
}

const cell = (text: string) => `"${(/^[=+@\t\r-]/.test(text) ? `'${text}` : text).replace(/"/g, '""')}"`;

function EventRow({ event }: { event: SchoolEvent }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState<"" | "edit" | "cancel">("");
  const cancel = useMutation({ mutationFn: () => del(`/school/events/${event.id}`), onSuccess: () => queryClient.invalidateQueries({ queryKey: EVENTS }) });
  const people = Array.isArray(event.coming) ? event.coming : [];
  const list = () =>
    downloadText(
      "inscrits.csv",
      `\ufeff${[[t("Entreprise"), t("Nom"), t("E-mail"), t("Téléphone"), t("Message")], ...people.map((one) => [one.company, one.name, one.email, one.phone, one.message])]
        .map((line) => line.map(cell).join(";"))
        .join("\r\n")}`,
      "text/csv;charset=utf-8",
    );
  return (
    <article className="job">
      <div className="job-main">
        <h3>
          {event.title}
          {event.over ? <span className="tag tag-warn">{t("Passée")}</span> : null}
        </h3>
        <p className="muted">{[formatMoment(event.starts_at), eventLength(event.duration), event.place].join(" · ")}</p>
        <p>
          {t("Entreprises : {count}", { count: event.firms })} · {t("Candidats : {count}", { count: event.students })}
          {event.seats ? ` / ${event.seats}` : ""}
        </p>
      </div>
      {people.length ? (
        <details>
          <summary>{t("Voir les inscrits")}</summary>
          <ul className="team">
            {people.map((one, index) => (
              <li className="app-row" key={index}>
                <div className="app-main">
                  <h3>
                    {[one.company, one.name].filter(Boolean).join(" · ")}
                    {one.company ? <span className="tag">{t("Entreprise")}</span> : null}
                  </h3>
                  {one.email ? <p className="muted small">{[one.email, one.phone].filter(Boolean).join(" · ")}</p> : null}
                  {one.message ? <p className="pre small">{one.message}</p> : null}
                </div>
              </li>
            ))}
          </ul>
          <button type="button" className="link-button" onClick={list}>
            {t("Télécharger la liste")}
          </button>
        </details>
      ) : null}
      {event.over ? null : open === "edit" ? (
        <EventForm event={event} onDone={() => setOpen("")} />
      ) : open === "cancel" ? (
        <div className="confirm stack">
          <p>{t("Toutes les personnes inscrites seront prévenues par e-mail.")}</p>
          <div className="row">
            <Button type="button" variant="danger" busy={cancel.isPending} onClick={() => cancel.mutate()}>
              {t("Annuler la rencontre")}
            </Button>
            <Button type="button" variant="secondary" onClick={() => setOpen("")}>
              {t("Retour")}
            </Button>
          </div>
        </div>
      ) : (
        <div className="row links">
          <button type="button" className="link-button" onClick={() => setOpen("edit")}>
            {t("Modifier")}
          </button>
          <button type="button" className="link-button" onClick={() => setOpen("cancel")}>
            {t("Annuler la rencontre")}
          </button>
        </div>
      )}
      <Alert>{message(cancel.error)}</Alert>
    </article>
  );
}

function Events() {
  const { data, isLoading, error } = useQuery({ queryKey: EVENTS, queryFn: () => get<{ events: SchoolEvent[] }>("/school/events").then((r) => r.events) });
  const [adding, setAdding] = useState(false);
  if (isLoading) return <Loading />;
  return (
    <div className="page">
      <h1>{t("Forums et rencontres")}</h1>
      <p className="muted">{t("Invitez les entreprises et vos élèves au même endroit. Chacun s'inscrit, reçoit un rappel la veille, et la date se met dans son agenda.")}</p>
      <Alert>{message(error)}</Alert>
      {adding ? (
        <EventForm onDone={() => setAdding(false)} />
      ) : (
        <div>
          <Button type="button" onClick={() => setAdding(true)}>
            {t("Organiser une rencontre")}
          </Button>
        </div>
      )}
      {data?.length === 0 && !adding ? (
        <Card>
          <Empty picture="people" title={t("Aucune rencontre prévue.")}>
            <p className="muted">{t("Forum, visite d'atelier, entretiens rapides, webinaire : commencez par une date.")}</p>
          </Empty>
        </Card>
      ) : null}
      <div className="jobs">
        {data?.map((event) => (
          <EventRow key={event.id} event={event} />
        ))}
      </div>
    </div>
  );
}

export function SchoolEventsPage() {
  return (
    <ApprovedSchool title={t("Forums et rencontres")}>
      <Events />
    </ApprovedSchool>
  );
}
