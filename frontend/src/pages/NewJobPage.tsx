import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { del, get, put } from "../api/client";
import type { NewJob, NewJobForm, StepCode } from "../api/newJob";
import { useAuth } from "../auth/AuthContext";
import { Icon, type IconName } from "../components/Icon";
import { AddToCalendar } from "../components/Interview";
import { MoodCard } from "../components/Mood";
import { Alert, Button, Card, Checkbox, Field, FoldCard, Loading, PageProblem, Select, TextInput } from "../components/ui";
import { msg, t } from "../i18n";
import { celebrate } from "../lib/confetti";
import { formatDate } from "../lib/format";
import { useCountUp } from "../lib/motion";
import { addDays, daysBetween, isoDay, longestTrial, notice, type Contract, type Notice, type Status } from "../lib/trial";

const CONTRACTS: Record<Contract, string> = {
  cdi: msg("CDI"),
  cdd: msg("CDD"),
  interim: msg("Intérim"),
  apprenticeship: msg("Alternance"),
  other: msg("Autre contrat"),
};
const STATUSES: Record<Status, string> = {
  employee: msg("Ouvrier ou employé"),
  supervisor: msg("Technicien ou agent de maîtrise"),
  manager: msg("Cadre"),
};
const NOTICES: Record<Notice, string> = {
  day: msg("24 heures"),
  two_days: msg("48 heures"),
  two_weeks: msg("2 semaines"),
  month: msg("1 mois"),
};

const STEPS: Record<StepCode, { title: string; text: string; icon: IconName }> = {
  contract: { icon: "paper", title: msg("Relire mon contrat"), text: msg("Salaire, horaires, durée de l'essai : tout doit correspondre à ce qui a été dit.") },
  papers: { icon: "upload", title: msg("Donner mes papiers"), text: msg("RIB, sécurité sociale, abonnement de transport : demandez aussi ce qui est remboursé.") },
  people: { icon: "people", title: msg("Retenir qui fait quoi"), text: msg("Notez les prénoms et la personne à voir pour chaque question.") },
  goals: { icon: "check", title: msg("Demander ce qu'on attend de moi"), text: msg("Une question simple : « Quelles sont les trois choses à réussir pendant mon essai ? »") },
  payslip: { icon: "chart", title: msg("Vérifier ma première fiche de paie"), text: msg("Heures, salaire brut, primes : signalez une erreur tout de suite, c'est normal.") },
  health: { icon: "help", title: msg("Passer la visite d'information"), text: msg("Avec un professionnel de santé au travail. C'est l'employeur qui prend le rendez-vous.") },
  talk: { icon: "chat", title: msg("Faire le point à mi-parcours"), text: msg("« Qu'est-ce qui va bien ? Que dois-je améliorer ? » Mieux vaut le savoir maintenant qu'à la fin.") },
  decision: { icon: "calendar", title: msg("Demander si nous continuons"), text: msg("Un essai prolongé doit être prévu au contrat et accepté par vous, par écrit, avant la fin.") },
};

/** When each step is best done. */
function plan(job: NewJob, france: boolean): Array<{ code: StepCode; day: string }> {
  const { started_on: start, trial_end: end } = job;
  const after = (days: number) => addDays(start, days);
  const days: Partial<Record<StepCode, string>> = {
    contract: start,
    papers: after(1),
    people: after(6),
    goals: after(9),
    payslip: after(35),
    health: france ? after(job.contract === "apprenticeship" ? 60 : 90) : undefined,
    talk: end ? after(Math.floor(daysBetween(start, end) / 2)) : after(30),
    decision: end ? [addDays(end, -7), start].sort()[1] : undefined,
  };
  return (Object.entries(days) as Array<[StepCode, string | undefined]>)
    .flatMap(([code, day]) => (day ? [{ code, day }] : []))
    .sort((a, b) => a.day.localeCompare(b.day));
}

function JobForm({ job, onSaved, onCancel }: { job: NewJob | null; onSaved: (job: NewJob) => void; onCancel?: () => void }) {
  const { user } = useAuth();
  const [params] = useSearchParams();
  const [form, setForm] = useState<NewJobForm>(
    () =>
      job ?? {
        title: params.get("poste") ?? "",
        company: params.get("entreprise") ?? "",
        contract: "cdi",
        status: "employee",
        started_on: isoDay(new Date()),
        contract_end: "",
        trial_end: "",
        remind: true,
      },
  );
  // The date follows the rest of the form until the person writes theirs.
  const [own, setOwn] = useState(Boolean(job));
  const france = (user?.country || "France") === "France";
  const longest = france ? longestTrial(form.contract, form.status, form.started_on, form.contract_end) : "";
  const trialEnd = own ? form.trial_end : longest;
  const set = (change: Partial<NewJobForm>) => setForm({ ...form, ...change });
  const save = useMutation({
    mutationFn: () => put<{ job: NewJob }>("/me/new-job", { ...form, contract_end: form.contract === "cdi" ? "" : form.contract_end, trial_end: trialEnd }),
    onSuccess: (saved) => onSaved(saved.job),
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate();
  }

  return (
    <Card title={job ? t("Corriger mon poste") : t("Mon nouveau poste")} voice="new-job-form">
      <form className="stack" onSubmit={submit}>
        <div className="grid-2">
          <Field label={t("Poste")}>
            <TextInput required maxLength={160} value={form.title} onChange={(event) => set({ title: event.target.value })} />
          </Field>
          <Field label={t("Entreprise")}>
            <TextInput maxLength={160} value={form.company} onChange={(event) => set({ company: event.target.value })} />
          </Field>
          <Field label={t("Contrat")}>
            <Select value={form.contract} onChange={(event) => set({ contract: event.target.value as Contract })}>
              {Object.entries(CONTRACTS).map(([value, label]) => (
                <option key={value} value={value}>
                  {t(label)}
                </option>
              ))}
            </Select>
          </Field>
          {form.contract === "cdi" && france ? (
            <Field label={t("Statut dans l'entreprise")}>
              <Select value={form.status} onChange={(event) => set({ status: event.target.value as Status })}>
                {Object.entries(STATUSES).map(([value, label]) => (
                  <option key={value} value={value}>
                    {t(label)}
                  </option>
                ))}
              </Select>
            </Field>
          ) : null}
          <Field label={t("Premier jour")}>
            <TextInput type="date" required value={form.started_on} onChange={(event) => set({ started_on: event.target.value })} />
          </Field>
          {form.contract === "cdi" ? null : (
            <Field label={t("Fin du contrat (facultatif)")}>
              <TextInput type="date" min={form.started_on} value={form.contract_end} onChange={(event) => set({ contract_end: event.target.value })} />
            </Field>
          )}
          <Field
            label={t("Fin de la période d'essai")}
            hint={
              longest && !own
                ? t("Durée la plus longue permise par la loi française. Votre contrat peut dire moins : c'est lui qui compte.")
                : form.contract === "apprenticeship" && france
                  ? t("En apprentissage, ce sont les 45 premiers jours passés dans l'entreprise, sans compter l'école.")
                  : t("Elle est écrite dans votre contrat. Laissez vide si vous n'en avez pas.")
            }
          >
            <TextInput
              type="date"
              min={form.started_on}
              value={trialEnd}
              onChange={(event) => {
                setOwn(true);
                set({ trial_end: event.target.value });
              }}
            />
          </Field>
        </div>
        <Checkbox label={t("M'écrire une semaine avant la fin de l'essai")} checked={form.remind} onChange={(event) => set({ remind: event.target.checked })} />
        <Alert>{save.error instanceof Error ? save.error.message : ""}</Alert>
        <div className="row">
          <Button type="submit" busy={save.isPending}>
            {job ? t("Enregistrer") : t("Suivre mes premiers jours")}
          </Button>
          {onCancel ? (
            <Button type="button" variant="secondary" onClick={onCancel}>
              {t("Annuler")}
            </Button>
          ) : null}
        </div>
      </form>
    </Card>
  );
}

/** Where the person is between the first day and the end of the trial period. */
function Journey({ job, steps, today }: { job: NewJob; steps: ReturnType<typeof plan>; today: string }) {
  const { started_on: start, trial_end: end } = job;
  const length = end ? Math.max(1, daysBetween(start, end)) : 90;
  const spent = daysBetween(start, today);
  const left = end ? daysBetween(today, end) : 0;
  const shown = useCountUp(Math.abs(spent < 0 ? spent : end && left >= 0 ? left : spent + 1), 700);
  const share = (days: number) => `${Math.min(100, Math.max(0, (days / length) * 100))}%`;
  const text =
    spent < 0
      ? t("avant votre premier jour")
      : !end
        ? t("dans l'entreprise")
        : left > 0
          ? t("avant la fin de votre essai")
          : left === 0
            ? t("Dernier jour de votre essai")
            : t("dans l'entreprise. Votre essai est terminé.");
  return (
    <section className="trial-journey" data-voice="trial">
      <p className="trial-count">
        {end && left === 0 && spent >= 0 ? null : <strong>{shown === 1 ? t("1 jour") : t("{count} jours", { count: shown })}</strong>} {text}
      </p>
      <div className="trial-track" aria-hidden="true">
        <span className="trial-done" style={{ width: share(spent) }} />
        {steps.filter(({ day }) => daysBetween(start, day) <= length).map(({ code, day }) => (
          <i key={code} className={job.steps.includes(code) ? "trial-dot trial-dot-on" : "trial-dot"} style={{ left: share(daysBetween(start, day)) }} />
        ))}
        <span className="trial-me" style={{ left: share(spent) }}>
          <Icon name="walk" size={22} />
        </span>
      </div>
      <p className="trial-ends small">
        <span>{formatDate(start, false)}</span>
        <span>{end ? formatDate(end, false) : ""}</span>
      </p>
    </section>
  );
}

function Steps({ job, steps, today, onSaved }: { job: NewJob; steps: ReturnType<typeof plan>; today: string; onSaved: (job: NewJob) => void }) {
  const tick = useMutation({
    scope: { id: "new-job-step" },
    mutationFn: (change: { step: StepCode; done: boolean }) => put<{ job: NewJob }>("/me/new-job/steps", change),
    onMutate: ({ step, done }) => onSaved({ ...job, steps: done ? [...job.steps, step] : job.steps.filter((other) => other !== step) }),
    onError: () => onSaved(job),
    onSuccess: (saved) => onSaved(saved.job),
  });
  const next = steps.find(({ code }) => !job.steps.includes(code))?.code;
  return (
    <Card title={t("Mes étapes ({done} sur {count})", { done: steps.filter(({ code }) => job.steps.includes(code)).length, count: steps.length })} voice="trial-steps">
      <ol className="trial-steps">
        {steps.map(({ code, day }, index) => {
          const done = job.steps.includes(code);
          return (
            <li key={code} className={done ? "trial-step-done" : code === next ? "trial-step-next" : ""} style={{ animationDelay: `${index * 60}ms` }}>
              <span className="trial-icon">
                <Icon name={done ? "check" : STEPS[code].icon} size={18} />
              </span>
              <div>
                <Checkbox label={t(STEPS[code].title)} checked={done} onChange={(event) => tick.mutate({ step: code, done: event.target.checked })} />
                <p className="muted small">{t(STEPS[code].text)}</p>
              </div>
              <span className={!done && day < today ? "small trial-late" : "muted small"}>{formatDate(day, false)}</span>
            </li>
          );
        })}
      </ol>
      <Alert>{tick.error instanceof Error ? tick.error.message : ""}</Alert>
    </Card>
  );
}

function Ending({ job, today, onSaved }: { job: NewJob; today: string; onSaved: (job: NewJob) => void }) {
  const [stopping, setStopping] = useState(false);
  const end = useMutation({
    mutationFn: (ending: NewJob["ending"]) => put<{ job: NewJob }>("/me/new-job/ending", { ending }),
    onSuccess: ({ job: saved }) => {
      if (saved.ending === "kept") celebrate();
      setStopping(false);
      onSaved(saved);
    },
  });
  return (
    <Card title={t("La fin de l'essai")} voice="trial-end">
      <div className="stack">
        {job.trial_end && job.trial_end >= today ? (
          <AddToCalendar
            event={{
              uid: "trial-end@dowsonbost",
              title: t("Fin de ma période d'essai : {title}", { title: job.title }),
              start: new Date(`${job.trial_end}T09:00:00`),
              end: new Date(`${job.trial_end}T09:30:00`),
              place: "",
              details: job.company,
            }}
          />
        ) : null}
        {stopping ? (
          <div className="confirm stack">
            <p>{t("Cela arrive, et cela ne dit rien de votre valeur. Voulez-vous le noter et repartir ?")}</p>
            <div className="row">
              <Button type="button" busy={end.isPending} onClick={() => end.mutate("stopped")}>
                {t("Oui, m'aider à repartir")}
              </Button>
              <Button type="button" variant="secondary" onClick={() => setStopping(false)}>
                {t("Annuler")}
              </Button>
            </div>
          </div>
        ) : (
          <div className="row">
            <Button type="button" busy={end.isPending} onClick={() => end.mutate("kept")}>
              <Icon name="check" size={18} /> {t("Je suis confirmé dans mon poste")}
            </Button>
            <Button type="button" variant="secondary" onClick={() => setStopping(true)}>
              {t("Mon contrat s'est arrêté")}
            </Button>
          </div>
        )}
        <Alert>{end.error instanceof Error ? end.error.message : ""}</Alert>
      </div>
    </Card>
  );
}

function Rights({ job, today }: { job: NewJob; today: string }) {
  const { employer, employee } = notice(job.started_on, today);
  return (
    <FoldCard title={t("Mes droits pendant l'essai")}>
      <ul className="plain-list">
        <li>{t("Vous pouvez partir sans donner de raison. Aujourd'hui, prévenez {delay} avant.", { delay: t(NOTICES[employee]) })}</li>
        <li>{t("Votre employeur peut aussi arrêter. Aujourd'hui, il doit vous prévenir {delay} avant.", { delay: t(NOTICES[employer]) })}</li>
        <li>{t("Un arrêt à cause de votre santé, d'une grossesse, de votre origine ou de vos opinions est interdit.")}</li>
        <li>{t("Chaque heure travaillée est payée, même si le contrat s'arrête le premier jour.")}</li>
      </ul>
      <p className="muted small">
        {t("Règles générales du droit français. Votre convention collective peut être plus favorable.")}{" "}
        <a href="https://www.service-public.gouv.fr/particuliers/vosdroits/F1643" target="_blank" rel="noopener noreferrer">
          {t("Lire la règle officielle")} ↗
        </a>
      </p>
    </FoldCard>
  );
}

/** After the end: congratulations, or a way back to the search. */
function Over({ job, france, onSaved, onForget }: { job: NewJob; france: boolean; onSaved: (job: NewJob) => void; onForget: () => void }) {
  const back = useMutation({ mutationFn: () => put<{ job: NewJob }>("/me/new-job/ending", { ending: "" }), onSuccess: (saved) => onSaved(saved.job) });
  const kept = job.ending === "kept";
  return (
    <Card title={kept ? t("Félicitations, vous êtes confirmé !") : t("On repart ensemble")} voice="trial-over">
      <div className="stack">
        <p>
          {kept
            ? t("Votre essai est derrière vous. Ajoutez ce poste à votre profil : il servira pour la suite.")
            : t("Voici trois choses utiles, dans l'ordre que vous voulez.")}
        </p>
        <div className="row">
          {kept ? (
            <>
              <Link className="btn btn-primary" to="/profil?onglet=parcours">
                {t("Mettre à jour mon profil")}
              </Link>
              <Link className="btn btn-secondary" to="/parrainage">
                {t("Aider un ami à trouver")}
              </Link>
            </>
          ) : (
            <>
              <Link className="btn btn-primary" to="/emplois">
                {t("Voir les offres")}
              </Link>
              <Link className="btn btn-secondary" to="/simulation">
                {t("M'entraîner à l'entretien")}
              </Link>
              <Link className="btn btn-secondary" to="/reconversion">
                {t("Découvrir des métiers proches")}
              </Link>
            </>
          )}
        </div>
        {!kept && france ? (
          <p className="muted small">
            {t("Un essai arrêté par l'employeur peut ouvrir droit au chômage : inscrivez-vous vite, même en cas de doute.")}{" "}
            <a href="https://www.francetravail.fr/" target="_blank" rel="noopener noreferrer">
              {t("Aller sur France Travail")} ↗
            </a>
          </p>
        ) : null}
        <div className="row links">
          <button type="button" className="link-button" onClick={onForget}>
            {t("Suivre un autre poste")}
          </button>
          <button type="button" className="link-button" onClick={() => back.mutate()}>
            {t("Revenir à mon suivi")}
          </button>
        </div>
      </div>
    </Card>
  );
}

export function NewJobPage() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const { data, error } = useQuery({ queryKey: ["new-job"], queryFn: () => get<{ job: NewJob | null }>("/me/new-job") });
  const [editing, setEditing] = useState(false);
  const [erasing, setErasing] = useState(false);
  const store = (job: NewJob | null) => {
    queryClient.setQueryData(["new-job"], { job });
    queryClient.invalidateQueries({ queryKey: ["today"] });
    setEditing(false);
    setErasing(false);
  };
  const forget = useMutation({ mutationFn: () => del("/me/new-job"), onSuccess: () => store(null) });

  const title = t("Mes premiers jours en poste");
  if (error) return <PageProblem title={title} error={error} />;
  if (!data) return <Loading />;
  const { job } = data;
  const today = isoDay(new Date());
  const france = (user?.country || "France") === "France";
  const steps = job ? plan(job, france) : [];

  return (
    <div className="page">
      <header>
        <h1>{title}</h1>
        <p className="muted">
          {job
            ? [job.title, job.company, t(CONTRACTS[job.contract])].filter(Boolean).join(" · ")
            : t("La période d'essai va dans les deux sens. Suivez les bonnes étapes, notez ce que vous vivez et gardez la date de fin en vue.")}
        </p>
      </header>
      {!job || editing ? <JobForm job={job} onSaved={store} onCancel={editing ? () => setEditing(false) : undefined} /> : null}
      {job && !editing && job.ending ? <Over job={job} france={france} onSaved={store} onForget={() => forget.mutate()} /> : null}
      {job && !editing && !job.ending ? (
        <>
          <Journey job={job} steps={steps} today={today} />
          <Steps job={job} steps={steps} today={today} onSaved={store} />
          {job.started_on <= today ? (
            <>
              <MoodCard job={job} onSaved={store} />
              <Ending job={job} today={today} onSaved={store} />
              {france && ["cdi", "cdd"].includes(job.contract) && job.trial_end >= today ? <Rights job={job} today={today} /> : null}
            </>
          ) : null}
          {erasing ? (
            <div className="confirm stack">
              <p>{t("Effacer ce poste, vos étapes et vos notes ? Rien n'est gardé.")}</p>
              <div className="row">
                <Button type="button" variant="danger" busy={forget.isPending} onClick={() => forget.mutate()}>
                  {t("Tout effacer")}
                </Button>
                <Button type="button" variant="secondary" onClick={() => setErasing(false)}>
                  {t("Annuler")}
                </Button>
              </div>
            </div>
          ) : (
            <div className="row links">
              <button type="button" className="link-button" onClick={() => setEditing(true)}>
                {t("Corriger mon poste")}
              </button>
              <button type="button" className="link-button" onClick={() => setErasing(true)}>
                {t("Effacer ce suivi")}
              </button>
            </div>
          )}
        </>
      ) : null}
      <Alert>{forget.error instanceof Error ? forget.error.message : ""}</Alert>
    </div>
  );
}
