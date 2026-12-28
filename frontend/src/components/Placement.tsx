import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { del, put } from "../api/client";
import { useStoreMySchool, type MySchool, type MySchoolAnswer, type Placement, type Visit, type VisitLevel, type VisitMode } from "../api/school";
import { msg, t } from "../i18n";
import { formatDate, formatMoment } from "../lib/format";
import { Collapse } from "./Collapse";
import { Alert, Button, Field, TextInput } from "./ui";

export const VISIT_MODES: Record<VisitMode, string> = { onsite: msg("Sur place"), video: msg("En visio"), phone: msg("Par téléphone") };
export const VISIT_LEVELS: Record<VisitLevel, string> = { good: msg("Tout va bien"), watch: msg("À suivre de près"), urgent: msg("Besoin d'aide vite") };

const EMPTY: Placement = { company: "", city: "", tutor_name: "", tutor_role: "", tutor_contact: "", starts_on: "", ends_on: "" };

/** Company and tutor, in one line each. */
export function PlacementLines({ placement }: { placement: Placement }) {
  const { company, city, tutor_name, tutor_role, tutor_contact, starts_on, ends_on } = placement;
  return (
    <div className="placement">
      <p>
        <strong>{company}</strong>
        {city ? ` · ${city}` : ""}
        <span className="muted small">
          {" · "}
          {ends_on
            ? t("du {start} au {end}", { start: formatDate(starts_on, false), end: formatDate(ends_on, false) })
            : t("depuis le {start}", { start: formatDate(starts_on, false) })}
        </span>
      </p>
      <p className="small">
        {t("Tuteur : {name}", { name: [tutor_name, tutor_role].filter(Boolean).join(", ") })}
        {tutor_contact ? (
          <>
            {" · "}
            {tutor_contact.includes("@") ? <a href={`mailto:${tutor_contact}`}>{tutor_contact}</a> : <a href={`tel:${tutor_contact.replace(/[^+\d]/g, "")}`}>{tutor_contact}</a>}
          </>
        ) : null}
      </p>
    </div>
  );
}

/** The visits of one student along a line, the next one first. `children`: what the school can do on one. */
export function VisitLine({ visits, children }: { visits: Visit[]; children?: (visit: Visit) => React.ReactNode }) {
  if (!visits.length) return null;
  return (
    <ol className="visit-line">
      {visits.map((visit) => (
        <li key={visit.id} className={`visit-${visit.level || "open"}`}>
          <p>
            <strong>{formatMoment(visit.visits_at)}</strong> <span className="muted small">{t(VISIT_MODES[visit.mode])}</span>
            {visit.level ? <span className={`tag visit-tag-${visit.level}`}>{t(VISIT_LEVELS[visit.level])}</span> : null}
          </p>
          {visit.report ? <p className="pre small">{visit.report}</p> : null}
          {visit.level && visit.author ? <p className="muted small">{t("Compte rendu de {name}", { name: visit.author })}</p> : null}
          {children?.(visit)}
        </li>
      ))}
    </ol>
  );
}

function PlacementForm({ value, onDone }: { value: Placement; onDone: () => void }) {
  const store = useStoreMySchool();
  const [form, setForm] = useState(value);
  const save = useMutation({
    mutationFn: () => put<MySchoolAnswer>("/me/school/placement", form),
    onSuccess: (answer) => {
      store(answer);
      onDone();
    },
  });
  const field = (name: keyof Placement, more: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <TextInput value={form[name]} onChange={(e) => setForm({ ...form, [name]: e.target.value })} {...more} />
  );
  return (
    <form
      className="confirm stack"
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        save.mutate();
      }}
    >
      <div className="grid-2">
        <Field label={t("Entreprise")}>{field("company", { required: true, minLength: 2, maxLength: 160 })}</Field>
        <Field label={t("Ville (facultatif)")}>{field("city", { maxLength: 100 })}</Field>
        <Field label={t("Nom de votre tuteur")}>{field("tutor_name", { required: true, minLength: 2, maxLength: 120 })}</Field>
        <Field label={t("Son poste (facultatif)")}>{field("tutor_role", { maxLength: 120 })}</Field>
        <Field label={t("Son e-mail ou téléphone de travail (facultatif)")} hint={t("Dites-lui d'abord que vous le donnez à votre école.")}>
          {field("tutor_contact", { maxLength: 200 })}
        </Field>
        <Field label={t("Début du contrat")}>{field("starts_on", { type: "date", required: true })}</Field>
        <Field label={t("Fin du contrat (facultatif)")}>{field("ends_on", { type: "date", min: form.starts_on })}</Field>
      </div>
      <Alert>{save.error instanceof Error ? save.error.message : ""}</Alert>
      <div className="row">
        <Button type="submit" busy={save.isPending}>
          {t("Partager avec mon école")}
        </Button>
        <Button type="button" variant="secondary" onClick={onDone}>
          {t("Annuler")}
        </Button>
      </div>
    </form>
  );
}

/** For the student: the company and the tutor they give to their school, and the visits that follow. */
export function MyPlacement({ school }: { school: MySchool }) {
  const store = useStoreMySchool();
  const { placement = null, visits = [], placement_asked_at } = school;
  const [open, setOpen] = useState(false);
  const [removing, setRemoving] = useState(false);
  const remove = useMutation({
    mutationFn: () => del<MySchoolAnswer>("/me/school/placement"),
    onSuccess: (answer) => {
      store(answer);
      setRemoving(false);
    },
  });
  return (
    <section className="stack">
      <h3>{t("Mon entreprise et mon tuteur")}</h3>
      {placement ? (
        <PlacementLines placement={placement} />
      ) : (
        <>
          {placement_asked_at ? <Alert kind="info">{t("Votre école aimerait venir vous voir en entreprise. Elle attend le nom de l'entreprise et de votre tuteur.")}</Alert> : null}
          <p>{t("Si vous les donnez, votre école peut organiser des visites pour vérifier que tout se passe bien. C'est vous qui décidez.")}</p>
        </>
      )}
      <VisitLine visits={visits} />
      {open || removing ? null : (
        <div className="row links">
          <button type="button" className={placement ? "link-button" : "btn btn-secondary btn-small"} onClick={() => setOpen(true)}>
            {placement ? t("Modifier") : t("Donner mon entreprise et mon tuteur")}
          </button>
          {placement ? (
            <button type="button" className="link-button" onClick={() => setRemoving(true)}>
              {t("Ne plus partager")}
            </button>
          ) : null}
        </div>
      )}
      <Collapse open={open}>
        <PlacementForm key={String(open)} value={placement ?? EMPTY} onDone={() => setOpen(false)} />
      </Collapse>
      {removing ? (
        <div className="confirm">
          <p>{t("Votre école ne verra plus votre entreprise ni votre tuteur. Les visites et leurs comptes rendus seront effacés.")}</p>
          <div className="row">
            <Button type="button" variant="danger" busy={remove.isPending} onClick={() => remove.mutate()}>
              {t("Ne plus partager")}
            </Button>
            <Button type="button" variant="secondary" onClick={() => setRemoving(false)}>
              {t("Annuler")}
            </Button>
          </div>
        </div>
      ) : null}
      <Alert>{remove.error instanceof Error ? remove.error.message : ""}</Alert>
    </section>
  );
}
