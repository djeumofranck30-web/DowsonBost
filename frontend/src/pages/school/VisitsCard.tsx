import { useState, type FormEvent } from "react";
import { del, post, put } from "../../api/client";
import type { FollowedStudent, SchoolStudents, Visit, VisitLevel, VisitMode, VisitStep } from "../../api/school";
import { Collapse } from "../../components/Collapse";
import { PlacementLines, VISIT_LEVELS, VISIT_MODES, VisitLine } from "../../components/Placement";
import { Alert, Button, Card, Field, Select, TextArea, TextInput } from "../../components/ui";
import { msg, t } from "../../i18n";
import { formatDate } from "../../lib/format";
import { useSlidingList } from "../../lib/motion";
import { problemOf, useChange } from "./useChange";

type Place = Exclude<VisitStep, ""> | "coming" | "done";

/** In the order of what cannot wait. */
const PLACES: Record<Place, string> = {
  report: msg("Compte rendu à écrire"),
  late: msg("Visite en retard"),
  plan: msg("À planifier"),
  coming: msg("Visite prévue"),
  done: msg("À jour"),
};

const isComing = (visit: Visit) => !visit.level && new Date(visit.visits_at) > new Date();
const placeOf = (student: FollowedStudent): Place => student.visit_step || (student.visits.some(isComing) ? "coming" : "done");

function PlanForm({ student, onDone }: { student: FollowedStudent; onDone: () => void }) {
  const [mode, setMode] = useState<VisitMode>("onsite");
  const [when, setWhen] = useState("");
  const plan = useChange(() => post(`/school/students/${student.id}/visits`, { mode, visits_at: new Date(when).toISOString() }), onDone);
  return (
    <form
      className="confirm stack"
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        plan.mutate();
      }}
    >
      <div className="grid-2">
        <Field label={t("Date et heure")} hint={t("Une visite déjà faite peut aussi être notée.")}>
          <TextInput type="datetime-local" required value={when} onChange={(e) => setWhen(e.target.value)} />
        </Field>
        <Field label={t("Comment ?")}>
          <Select value={mode} onChange={(e) => setMode(e.target.value as VisitMode)}>
            {Object.entries(VISIT_MODES).map(([value, label]) => (
              <option key={value} value={value}>
                {t(label)}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <p className="muted small">{t("L'élève est prévenu par e-mail et la visite entre dans vos calendriers. Au tuteur, c'est vous qui écrivez.")}</p>
      <Alert>{problemOf(plan)}</Alert>
      <div className="row">
        <Button type="submit" busy={plan.isPending}>
          {t("Enregistrer la visite")}
        </Button>
        <Button type="button" variant="secondary" onClick={onDone}>
          {t("Annuler")}
        </Button>
      </div>
    </form>
  );
}

function ReportForm({ visit, onDone }: { visit: Visit; onDone: () => void }) {
  const [level, setLevel] = useState<VisitLevel | "">(visit.level);
  const [report, setReport] = useState(visit.report);
  const save = useChange(() => put(`/school/visits/${visit.id}`, { level, report }), onDone);
  return (
    <form
      className="confirm stack"
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        save.mutate();
      }}
    >
      <Field label={t("Comment cela se passe-t-il ?")} group>
        <div className="level-choices">
          {(Object.keys(VISIT_LEVELS) as VisitLevel[]).map((one) => (
            <label key={one} className={`level-${one}`}>
              <input type="radio" name={`level-${visit.id}`} required checked={level === one} onChange={() => setLevel(one)} />
              {t(VISIT_LEVELS[one])}
            </label>
          ))}
        </div>
      </Field>
      <Field label={t("Compte rendu")} hint={t("L'élève lit ce compte rendu sur son profil.")}>
        <TextArea rows={3} maxLength={2000} value={report} onChange={(e) => setReport(e.target.value)} />
      </Field>
      <Alert>{problemOf(save)}</Alert>
      <div className="row">
        <Button type="submit" busy={save.isPending}>
          {t("Enregistrer")}
        </Button>
        <Button type="button" variant="secondary" onClick={onDone}>
          {t("Annuler")}
        </Button>
      </div>
    </form>
  );
}

function VisitActions({ visit }: { visit: Visit }) {
  const [open, setOpen] = useState(false);
  const cancel = useChange(() => del(`/school/visits/${visit.id}`));
  if (isComing(visit)) {
    return (
      <>
        <button type="button" className="link-button" disabled={cancel.isPending} onClick={() => cancel.mutate()}>
          {t("Annuler la visite")}
        </button>
        <Alert>{problemOf(cancel)}</Alert>
      </>
    );
  }
  return (
    <>
      {open ? null : (
        <button type="button" className={visit.level ? "link-button" : "btn btn-primary btn-small"} onClick={() => setOpen(true)}>
          {visit.level ? t("Corriger") : t("Écrire le compte rendu")}
        </button>
      )}
      <Collapse open={open}>
        <ReportForm key={String(open)} visit={visit} onDone={() => setOpen(false)} />
      </Collapse>
    </>
  );
}

function Worker({ student }: { student: FollowedStudent }) {
  const [planning, setPlanning] = useState(false);
  const place = placeOf(student);
  return (
    <article className="job" data-key={student.id}>
      <div className="job-main">
        <h3>
          {student.name}
          <span className={`tag ${place === "late" || place === "report" ? "tag-warn" : ""}`}>{t(PLACES[place])}</span>
        </h3>
        {student.placement ? <PlacementLines placement={student.placement} /> : null}
      </div>
      <VisitLine visits={student.visits}>{(visit) => <VisitActions visit={visit} />}</VisitLine>
      {planning ? null : (
        <div>
          <button type="button" className={`btn btn-small ${place === "late" || place === "plan" ? "btn-primary" : "btn-secondary"}`} onClick={() => setPlanning(true)}>
            {t("Planifier une visite")}
          </button>
        </div>
      )}
      <Collapse open={planning}>
        <PlanForm student={student} onDone={() => setPlanning(false)} />
      </Collapse>
    </article>
  );
}

/** Those who found: only the student can say where they work. */
function ToAsk({ student }: { student: FollowedStudent }) {
  const ask = useChange(() => post(`/school/students/${student.id}/ask-placement`));
  return (
    <li className="app-row">
      <div className="app-main">
        <h3>{student.name}</h3>
        {student.placement_asked_at ? <p className="muted small">{t("Demandé le {date}", { date: formatDate(student.placement_asked_at, false) })}</p> : null}
        <Alert>{problemOf(ask)}</Alert>
      </div>
      {student.placement_asked_at ? null : (
        <button type="button" className="btn btn-secondary btn-small" aria-label={t("Demander son entreprise à {name}", { name: student.name })} disabled={ask.isPending} onClick={() => ask.mutate()}>
          {t("Demander son entreprise")}
        </button>
      )}
    </li>
  );
}

/** Visits of the students who work, what cannot wait at the top. */
export function VisitsCard({ data }: { data: SchoolStudents }) {
  const [place, setPlace] = useState<Place | "">("");
  const list = useSlidingList<HTMLDivElement>();
  const order = Object.keys(PLACES) as Place[];
  const workers = data.followed
    .filter((student) => student.placement)
    .sort((a, b) => order.indexOf(placeOf(a)) - order.indexOf(placeOf(b)) || a.name.localeCompare(b.name));
  const unknown = data.followed.filter((student) => student.found && !student.placement);
  if (!workers.length && !unknown.length) return null;
  const count = (one: Place) => workers.filter((student) => placeOf(student) === one).length;
  // The last one of a step has just left it: everything is shown again.
  const chosen = place && count(place) ? place : "";
  return (
    <Card title={t("Visites en entreprise et tuteurs")}>
      <div className="stack">
        {workers.length ? (
          <>
            <div className="visit-steps" role="group" aria-label={t("Trier les visites")}>
              {order.map((one) => (
                <button key={one} type="button" className={`visit-step visit-step-${one}`} aria-pressed={chosen === one} disabled={!count(one)} onClick={() => setPlace(chosen === one ? "" : one)}>
                  <strong>{count(one)}</strong>
                  {t(PLACES[one])}
                </button>
              ))}
            </div>
            <div className="jobs" ref={list}>
              {workers
                .filter((student) => !chosen || placeOf(student) === chosen)
                .map((student) => (
                  <Worker key={student.id} student={student} />
                ))}
            </div>
          </>
        ) : null}
        {unknown.length ? (
          <div className="stack">
            <p>{t("Ces élèves ont trouvé, mais n'ont pas dit où. Vous pouvez leur demander, ils sont libres de répondre.")}</p>
            <ul className="team">
              {unknown.map((student) => (
                <ToAsk key={student.id} student={student} />
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </Card>
  );
}
