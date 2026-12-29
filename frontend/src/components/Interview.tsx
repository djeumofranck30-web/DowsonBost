import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { del, post, put } from "../api/client";
import { IN_SITE, INTERVIEW_MODES, roomPath, useCompanyHome, type Application, type Interview, type MyApplication } from "../api/company";
import { useReadOnly } from "../auth/readOnly";
import { t } from "../i18n";
import { googleCalendarLink, interviewEvent, interviewFile, type CalendarEvent } from "../lib/calendar";
import { downloadText } from "../lib/download";
import { formatMoment } from "../lib/format";
import { Alert, Button, Checkbox, Field, Select, TextArea, TextInput } from "./ui";

const MAX_SLOTS = 3;
const DURATIONS = [15, 30, 45, 60, 90, 120];

const isPast = (moment: string) => new Date(moment).getTime() <= Date.now();

/** Value of a `datetime-local` field, in the time zone of the device. */
function localInput(date: Date): string {
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

/** How long, how and where. */
export function Practical({ interview, id }: { interview: Interview; /** Of the application. */ id: number }) {
  const { mode, place, note } = interview;
  if (place === IN_SITE) {
    return (
      <>
        <p className="muted small">
          {t("{count} minutes", { count: interview.duration })} · {t("En visio dans DowsonBost, sans rien installer")}
        </p>
        {interview.status === "accepted" ? (
          <Link className="btn btn-primary btn-small" to={roomPath(id)}>
            {t("Rejoindre l'entretien vidéo")}
          </Link>
        ) : null}
        {note ? <p className="pre small">{note}</p> : null}
      </>
    );
  }
  return (
    <>
      <p className="muted small">
        {[t("{count} minutes", { count: interview.duration }), t(INTERVIEW_MODES[mode]), mode === "video" ? "" : place].filter(Boolean).join(" · ")}
        {mode === "video" ? (
          <>
            {" · "}
            <a href={place} target="_blank" rel="noopener noreferrer">
              {t("Ouvrir le lien de la visio")}
            </a>
          </>
        ) : null}
      </p>
      {note ? <p className="pre small">{note}</p> : null}
    </>
  );
}

interface ProposalProps {
  application?: Pick<Application, "id" | "interview">;
  /** Instead of one application: the same dates for several applicants of an offer. */
  group?: { offerId: number; ids: number[] };
  /** `invited`: how many got the dates; undefined when the form was closed. */
  onDone: (invited?: number) => void;
}

export function ProposalForm({ application, group, onDone }: ProposalProps) {
  const home = useCompanyHome().data;
  const company = home?.company;
  const address = company ? [company.address, [company.postal_code, company.city].filter(Boolean).join(" ")].filter(Boolean).join(", ") : "";
  const before = application?.interview;
  const [slots, setSlots] = useState([""]);
  const [duration, setDuration] = useState(before?.duration ?? 30);
  const [mode, setMode] = useState<Interview["mode"]>(before?.mode ?? "onsite");
  const [place, setPlace] = useState(before && before.place !== IN_SITE ? before.place : before ? "" : address);
  const [note, setNote] = useState(before?.note ?? "");
  const [inSite, setInSite] = useState(!before || before.place === IN_SITE);
  const here = mode === "video" && Boolean(home?.video) && inSite;
  const queryClient = useQueryClient();
  const send = useMutation({
    mutationFn: async () => {
      const proposal = {
        slots: slots.filter(Boolean).map((slot) => new Date(slot).toISOString()),
        duration,
        mode,
        place: here ? "" : place,
        in_site: here,
        note,
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
      };
      if (group) return (await post<{ invited: number }>(`/company/offers/${group.offerId}/interviews`, { ...proposal, application_ids: group.ids })).invited;
      await put(`/company/applications/${application!.id}/interview`, proposal);
      return 1;
    },
    onSuccess: async (invited) => {
      await queryClient.invalidateQueries({ queryKey: ["company"] });
      onDone(invited);
    },
  });
  const placeLabels = { onsite: t("Adresse"), video: t("Lien de la visio"), phone: t("Numéro ou précision (facultatif)") };

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    send.mutate();
  }

  return (
    <form className="confirm stack" onSubmit={onSubmit}>
      <Field group label={t("Dates proposées")} hint={t("Le candidat en choisit une. L'heure est celle de votre appareil.")}>
        <div className="grid-2">
          {slots.map((slot, index) => (
            <TextInput
              key={index}
              type="datetime-local"
              aria-label={t("Date {number}", { number: index + 1 })}
              required={index === 0}
              min={localInput(new Date())}
              value={slot}
              onChange={(e) => setSlots(slots.map((old, at) => (at === index ? e.target.value : old)))}
            />
          ))}
        </div>
      </Field>
      {slots.length < MAX_SLOTS ? (
        <div>
          <button type="button" className="link-button" onClick={() => setSlots([...slots, ""])}>
            {t("Ajouter une date")}
          </button>
        </div>
      ) : null}
      <div className="grid-2">
        <Field label={t("Type d'entretien")}>
          <Select
            value={mode}
            onChange={(e) => {
              const next = e.target.value as Interview["mode"];
              setMode(next);
              setPlace(next === "onsite" ? address : "");
            }}
          >
            {Object.entries(INTERVIEW_MODES).map(([value, label]) => (
              <option key={value} value={value}>
                {t(label)}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={t("Durée")}>
          <Select value={duration} onChange={(e) => setDuration(Number(e.target.value))}>
            {DURATIONS.map((count) => (
              <option key={count} value={count}>
                {t("{count} minutes", { count })}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      {mode === "video" && home?.video ? (
        <Checkbox label={t("Dans DowsonBost : le candidat rejoint l'appel depuis le site, sans rien installer")} checked={inSite} onChange={(e) => setInSite(e.target.checked)} />
      ) : null}
      {here ? null : (
      <Field label={placeLabels[mode]}>
        <TextInput
          type={mode === "video" ? "url" : "text"}
          placeholder={mode === "video" ? "https://" : undefined}
          required={mode !== "phone"}
          maxLength={300}
          value={place}
          onChange={(e) => setPlace(e.target.value)}
        />
      </Field>
      )}
      <Field label={t("Informations pour le candidat (facultatif)")}>
        <TextArea rows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
      <Alert>{send.error instanceof Error ? send.error.message : ""}</Alert>
      <div className="row">
        <Button type="submit" busy={send.isPending}>
          {group ? t("Envoyer aux candidats ({count})", { count: group.ids.length }) : t("Envoyer au candidat")}
        </Button>
        <Button type="button" variant="secondary" onClick={() => onDone()}>
          {t("Annuler")}
        </Button>
      </div>
    </form>
  );
}

/** Company side: propose dates, follow the answer, cancel. */
export function CompanyInterview({ application }: { application: Application }) {
  const interview = application.interview;
  const queryClient = useQueryClient();
  const [proposing, setProposing] = useState(false);
  const readOnly = useReadOnly();
  const [asking, setAsking] = useState(false);
  const cancel = useMutation({
    mutationFn: () => del(`/company/applications/${application.id}/interview`),
    onSuccess: () => {
      setAsking(false);
      return queryClient.invalidateQueries({ queryKey: ["company"] });
    },
  });
  const over = ["hired", "rejected"].includes(application.status);
  if ((over || readOnly) && !interview) return null;
  const upcoming =
    interview?.status === "accepted" ? !isPast(interview.starts_at!) : interview?.status === "proposed" && !interview.slots.every(isPast);
  return (
    <div className="stack interview-plan">
      {interview ? (
        <div>
          {interview.status === "accepted" ? (
            <p>
              <strong>{t("Entretien confirmé : {date}", { date: formatMoment(interview.starts_at!) })}</strong>
            </p>
          ) : null}
          {interview.status === "proposed" ? (
            <>
              <p>
                <strong>{upcoming ? t("Entretien proposé, réponse attendue") : t("Les dates proposées sont passées")}</strong>
              </p>
              <ul>
                {interview.slots.map((slot) => (
                  <li key={slot}>{formatMoment(slot)}</li>
                ))}
              </ul>
            </>
          ) : null}
          {interview.status === "declined" ? (
            <p>
              <strong>{t("Le candidat n'est pas disponible à ces dates")}</strong>
            </p>
          ) : null}
          {interview.status === "cancelled" ? <p className="muted">{t("Entretien annulé")}</p> : null}
          {["accepted", "proposed"].includes(interview.status) ? <Practical interview={interview} id={application.id} /> : null}
          {interview.answer ? <p className="pre small">{t("Message du candidat : {text}", { text: interview.answer })}</p> : null}
        </div>
      ) : null}
      {proposing && !over ? (
        <ProposalForm application={application} onDone={() => setProposing(false)} />
      ) : readOnly ? null : (
        <div className="row links">
          {over ? null : (
            <Button type="button" className="btn btn-secondary btn-small" onClick={() => setProposing(true)}>
              {interview ? t("Proposer d'autres dates") : t("Proposer un entretien")}
            </Button>
          )}
          {upcoming ? (
            <button type="button" className="link-button" disabled={cancel.isPending} onClick={() => (asking ? cancel.mutate() : setAsking(true))}>
              {asking ? t("Confirmer l'annulation") : t("Annuler l'entretien")}
            </button>
          ) : null}
        </div>
      )}
      <Alert>{cancel.error instanceof Error ? cancel.error.message : ""}</Alert>
    </div>
  );
}

/** A file for the calendar of the phone or computer (Apple, Outlook…), or Google's page. */
export function AddToCalendar({ event }: { event: CalendarEvent | null }) {
  if (!event) return null;
  return (
    <div className="row links">
      <button type="button" className="btn btn-secondary btn-small" onClick={() => downloadText("entretien.ics", interviewFile(event), "text/calendar;charset=utf-8")}>
        {t("Ajouter à mon agenda")}
      </button>
      <a href={googleCalendarLink(event)} target="_blank" rel="noopener noreferrer">
        {t("Google Agenda")}
      </a>
    </div>
  );
}

export function CalendarNote() {
  return <p className="muted small">{t("Cette copie ne suit pas les changements de date. Pour un agenda toujours à jour, activez la synchronisation dans votre profil.")}</p>;
}

/** Candidate side: pick a date, or say that none suits. */
export function CandidateInterview({ application }: { application: MyApplication }) {
  const interview = application.interview;
  const queryClient = useQueryClient();
  const [chosen, setChosen] = useState("");
  const [declining, setDeclining] = useState(false);
  const [message, setMessage] = useState("");
  const answer = useMutation({
    mutationFn: (starts_at: string | null) => post(`/company-applications/${application.id}/interview`, { starts_at, message: starts_at ? "" : message }),
    onSuccess: () => {
      setDeclining(false);
      setMessage("");
    },
    // Also after a refusal: the company may have changed the dates.
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["company-applications"] }),
  });
  if (!interview) return null;
  const open = interview.slots.filter((slot) => !isPast(slot));
  const accepted = interview.status === "accepted";
  const waiting = interview.status === "proposed" && open.length > 0;
  return (
    <div className="stack interview-plan">
      {accepted ? (
        <p>
          <strong>{t("Entretien confirmé : {date}", { date: formatMoment(interview.starts_at!) })}</strong>
        </p>
      ) : null}
      {waiting ? (
        <Field group label={t("L'entreprise vous propose un entretien. Choisissez une date :")}>
          {open.map((slot) => (
            <label className="radio" key={slot}>
              <input type="radio" name={`interview-${application.id}`} checked={chosen === slot} onChange={() => setChosen(slot)} />
              <span>{formatMoment(slot)}</span>
            </label>
          ))}
        </Field>
      ) : null}
      {interview.status === "proposed" && !waiting ? <p className="muted">{t("Les dates proposées sont passées")}</p> : null}
      {interview.status === "declined" ? <p className="muted">{t("Vous avez répondu que vous n'êtes pas disponible. L'entreprise peut proposer d'autres dates.")}</p> : null}
      {interview.status === "cancelled" ? <p className="muted">{t("Entretien annulé")}</p> : null}
      {accepted || waiting ? (
        <div>
          <Practical interview={interview} id={application.id} />
        </div>
      ) : null}
      {accepted && !isPast(interview.starts_at!) ? (
        <div>
          <AddToCalendar event={interviewEvent(application)} />
          <CalendarNote />
        </div>
      ) : null}
      {declining ? (
        <div className="confirm stack">
          <Field label={t("Votre message à l'entreprise (facultatif)")}>
            <TextArea rows={2} maxLength={1000} value={message} onChange={(e) => setMessage(e.target.value)} />
          </Field>
          <div className="row">
            <Button type="button" busy={answer.isPending} onClick={() => answer.mutate(null)}>
              {t("Envoyer ma réponse")}
            </Button>
            <Button type="button" variant="secondary" onClick={() => setDeclining(false)}>
              {t("Annuler")}
            </Button>
          </div>
        </div>
      ) : waiting || (accepted && !isPast(interview.starts_at!)) ? (
        <div className="row links">
          {waiting ? (
            <Button type="button" className="btn btn-primary btn-small" busy={answer.isPending} disabled={!open.includes(chosen)} onClick={() => answer.mutate(chosen)}>
              {t("Confirmer cette date")}
            </Button>
          ) : null}
          <button type="button" className="link-button" onClick={() => setDeclining(true)}>
            {accepted ? t("Je ne peux plus venir") : t("Aucune date ne me convient")}
          </button>
        </div>
      ) : null}
      <Alert>{answer.error instanceof Error ? answer.error.message : ""}</Alert>
    </div>
  );
}
