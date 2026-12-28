import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { del, post, put } from "../../api/client";
import { SEARCH_STATUSES } from "../../api/company";
import { invitationPath, STUDENTS, useSchoolHome, useStudents, type SchoolGroup, type SchoolStudents } from "../../api/school";
import { Empty } from "../../components/Empty";
import { ProgressLine } from "../../components/MySchool";
import { Alert, Button, Card, Field, FileDrop, Loading, Select, TextArea, TextInput } from "../../components/ui";
import { getLanguage, msg, t } from "../../i18n";
import { downloadText } from "../../lib/download";
import { formatDate, formatMoment } from "../../lib/format";

const message = (error: unknown) => (error instanceof Error ? error.message : "");
/** Names of columns that the server reads, in French or in English. */
const emptyList = () => (getLanguage() === "fr" ? "\ufeffNom;Prénom;E-mail;Classe\r\n" : "\ufeffLast name;First name;E-mail;Class\r\n");
const linkOf = (code: string) => `${window.location.origin}${invitationPath(code)}`;

function useChange<T = void>(change: (value: T) => Promise<unknown>, after?: () => void) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: change,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["school"] });
      after?.();
    },
  });
}

function CopyLink({ code, name }: { code: string; name: string }) {
  const [copied, setCopied] = useState(false);
  const link = linkOf(code);
  return (
    <div className="invite-link">
      <TextInput readOnly aria-label={t("Lien d'invitation de {name}", { name })} value={link} onFocus={(event) => event.target.select()} />
      <Button type="button" variant="secondary" onClick={() => navigator.clipboard?.writeText(link).then(() => setCopied(true), () => undefined)}>
        <span aria-live="polite">{copied ? t("Lien copié") : t("Copier le lien")}</span>
      </Button>
    </div>
  );
}

function GroupRow({ group }: { group: SchoolGroup }) {
  const [open, setOpen] = useState<"" | "rename" | "remove">("");
  const [name, setName] = useState(group.name);
  const rename = useChange(() => put(`/school/groups/${group.id}`, { name }), () => setOpen(""));
  const remove = useChange(() => del(`/school/groups/${group.id}`));
  return (
    <li className="stack group-row">
      <div className="app-row">
        <div className="app-main">
          <h3>{group.name}</h3>
          <p className="muted small">
            {[
              t("élèves : {count}", { count: group.students }),
              group.found === null ? "" : t("ont trouvé : {count}", { count: group.found }),
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
        </div>
        {open ? null : (
          <div className="row links">
            <button type="button" className="link-button" aria-label={t("Renommer {name}", { name: group.name })} onClick={() => setOpen("rename")}>
              {t("Renommer")}
            </button>
            <button type="button" className="link-button" aria-label={t("Supprimer {name}", { name: group.name })} onClick={() => setOpen("remove")}>
              {t("Supprimer")}
            </button>
          </div>
        )}
      </div>
      {open === "rename" ? (
        <form
          className="row"
          onSubmit={(event: FormEvent) => {
            event.preventDefault();
            rename.mutate();
          }}
        >
          <TextInput required minLength={2} maxLength={80} aria-label={t("Nom du groupe")} value={name} onChange={(e) => setName(e.target.value)} />
          <Button type="submit" busy={rename.isPending}>
            {t("Enregistrer")}
          </Button>
        </form>
      ) : null}
      {open === "remove" ? (
        <div className="confirm stack">
          <p>{t("Les élèves restent dans votre espace, sans groupe. Le lien du groupe ne marchera plus.")}</p>
          <div className="row">
            <Button type="button" variant="danger" busy={remove.isPending} onClick={() => remove.mutate()}>
              {t("Supprimer le groupe")}
            </Button>
            <Button type="button" variant="secondary" onClick={() => setOpen("")}>
              {t("Annuler")}
            </Button>
          </div>
        </div>
      ) : null}
      <CopyLink code={group.code} name={group.name} />
      <Alert>{message(rename.error ?? remove.error)}</Alert>
    </li>
  );
}

function GroupsCard({ groups }: { groups: SchoolGroup[] }) {
  const [name, setName] = useState("");
  const add = useChange(() => post("/school/groups", { name }), () => setName(""));
  return (
    <Card title={t("Classes et formations")}>
      <div className="stack">
        <p className="muted small">{t("Chaque groupe a son propre lien : l'élève qui l'ouvre y est rangé tout seul. Vous pouvez ensuite envoyer une offre à un seul groupe.")}</p>
        <ul className="team">
          {groups.map((group) => (
            <GroupRow key={group.id} group={group} />
          ))}
        </ul>
        <form
          className="stack"
          onSubmit={(event: FormEvent) => {
            event.preventDefault();
            add.mutate();
          }}
        >
          <Field label={t("Nouveau groupe")}>
            <TextInput required minLength={2} maxLength={80} placeholder={t("ex. BTS MCO 1re année")} value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <Alert>{message(add.error)}</Alert>
          <div>
            <Button type="submit" busy={add.isPending}>
              {t("Créer le groupe")}
            </Button>
          </div>
        </form>
      </div>
    </Card>
  );
}

interface Line {
  line: number;
  name: string;
  email: string;
  group: string;
  problem: "" | "email" | "empty" | "twice";
}

const PROBLEMS: Record<string, string> = { email: msg("Adresse e-mail à corriger"), empty: msg("Adresse e-mail absente"), twice: msg("Déjà dans le fichier") };

/** Personal invitations for a whole class, from a spreadsheet. */
function ImportCard({ invitations }: { invitations: SchoolStudents["invitations"] }) {
  const queryClient = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const send = useMutation({
    mutationFn: ({ chosen, save }: { chosen: File; save: boolean }) => {
      const form = new FormData();
      form.append("file", chosen);
      form.append("save", String(save));
      return post<{ lines: Line[]; invited: number }>("/school/student-list", form);
    },
    onSuccess: (_, { save }) => (save ? queryClient.invalidateQueries({ queryKey: STUDENTS }) : undefined),
  });
  const cancel = useChange((id: number) => del(`/school/student-invitations/${id}`));
  const lines = send.data?.lines ?? [];
  const ready = lines.filter((line) => !line.problem).length;
  const done = send.isSuccess && send.variables.save;
  return (
    <Card title={t("Inviter avec votre liste d'élèves")}>
      <div className="stack">
        <p>{t("Un fichier CSV avec le nom, l'e-mail et la classe. Chaque élève reçoit son lien personnel et décide d'accepter ou non : personne n'est inscrit à sa place.")}</p>
        <div>
          <button type="button" className="link-button" onClick={() => downloadText("eleves.csv", emptyList(), "text/csv;charset=utf-8")}>
            {t("Télécharger un modèle vide")}
          </button>
        </div>
        <FileDrop
          text={file ? file.name : t("Choisissez ou déposez votre fichier CSV")}
          accept=".csv,text/csv,.txt"
          aria-label={t("Fichier des élèves")}
          onChange={(event) => {
            const chosen = event.target.files?.[0];
            event.target.value = "";
            if (!chosen) return;
            setFile(chosen);
            send.mutate({ chosen, save: false });
          }}
        />
        <Alert>{message(send.error)}</Alert>
        {lines.length && !done ? (
          <>
            <div className="table-scroll">
              <table className="lines">
                <thead>
                  <tr>
                    <th scope="col">{t("Ligne")}</th>
                    <th scope="col">{t("Élève")}</th>
                    <th scope="col">{t("Groupe")}</th>
                  </tr>
                </thead>
                <tbody>
                  {lines.map((line) => (
                    <tr key={line.line}>
                      <td>{line.line}</td>
                      <td>
                        <strong>{line.name}</strong> <span className="muted small">{line.email}</span>
                        {line.problem ? <span className="tag tag-warn">{t(PROBLEMS[line.problem])}</span> : null}
                      </td>
                      <td>{line.group}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {ready ? (
              <div>
                <Button type="button" busy={send.isPending} onClick={() => file && send.mutate({ chosen: file, save: true })}>
                  {t("Envoyer {count} invitations", { count: ready })}
                </Button>
              </div>
            ) : null}
            <p className="muted small">{t("Utilisez seulement les adresses que vos élèves vous ont données pour leur scolarité. Sans réponse, elles sont effacées après 90 jours.")}</p>
          </>
        ) : null}
        {done ? <Alert kind="success">{t("Invitations parties : {count}. Un élève déjà invité n'est pas relancé.", { count: send.data.invited })}</Alert> : null}
        {invitations.length ? (
          <details open={done}>
            <summary>{t("Élèves invités qui n'ont pas encore répondu : {count}", { count: invitations.length })}</summary>
            <ul className="team">
              {invitations.map((one) => (
                <li className="app-row" key={one.id}>
                  <div className="app-main">
                    <h3>{one.name || one.email}</h3>
                    <p className="muted small">
                      {[one.name ? one.email : "", one.group, one.sent_at ? t("invité le {date}", { date: formatDate(one.sent_at, false) }) : t("e-mail pas encore envoyé")].filter(Boolean).join(" · ")}
                    </p>
                    {one.code ? <CopyLink code={one.code} name={one.name || one.email} /> : null}
                  </div>
                  <button type="button" className="link-button" disabled={cancel.isPending} aria-label={t("Annuler l'invitation de {name}", { name: one.name || one.email })} onClick={() => cancel.mutate(one.id)}>
                    {t("Annuler")}
                  </button>
                </li>
              ))}
            </ul>
          </details>
        ) : null}
        <Alert>{message(cancel.error)}</Alert>
      </div>
    </Card>
  );
}

function Student({ student, groups }: { student: SchoolStudents["followed"][number]; groups: SchoolGroup[] }) {
  const path = `/school/students/${student.id}`;
  const [note, setNote] = useState("");
  const [planning, setPlanning] = useState(false);
  const [when, setWhen] = useState("");
  const [place, setPlace] = useState(student.meets_place);
  const move = useChange((group_id: number) => put(`${path}/group`, { group_id }));
  const write = useChange(() => post(`${path}/notes`, { body: note }), () => setNote(""));
  const erase = useChange((id: number) => del(`/school/student-notes/${id}`));
  const meet = useChange((meets_at: string) => put(`${path}/meeting`, { meets_at, place }), () => setPlanning(false));
  const problem = [move, write, erase, meet].find((one) => one.error)?.error;
  return (
    <article className="job">
      <div className="job-main">
        <h3>
          {[student.name, student.title].filter(Boolean).join(" · ")}
          <span className={`tag ${student.found ? "" : "tag-warn"}`}>{student.found ? t("A trouvé") : t(SEARCH_STATUSES[student.search_status] ?? msg("Cherche encore"))}</span>
        </h3>
        <ProgressLine progress={student} />
      </div>
      {student.meets_at ? (
        <p>
          <strong>{t("Rendez-vous : {date}", { date: formatMoment(student.meets_at) })}</strong>
          {student.meets_place ? ` · ${student.meets_place}` : ""}
        </p>
      ) : null}
      <div className="row links">
        <button type="button" className="btn btn-secondary btn-small" aria-expanded={planning} onClick={() => setPlanning(!planning)}>
          {student.meets_at ? t("Changer le rendez-vous") : t("Fixer un rendez-vous")}
        </button>
        {student.meets_at ? (
          <button type="button" className="link-button" disabled={meet.isPending} onClick={() => meet.mutate("")}>
            {t("Annuler le rendez-vous")}
          </button>
        ) : null}
        {groups.length ? (
          <div className="job-status">
            <Select aria-label={t("Groupe de {name}", { name: student.name })} value={student.group_id} disabled={move.isPending} onChange={(e) => move.mutate(Number(e.target.value))}>
              <option value={0}>{t("Sans groupe")}</option>
              {groups.map((group) => (
                <option key={group.id} value={group.id}>
                  {group.name}
                </option>
              ))}
            </Select>
          </div>
        ) : null}
      </div>
      {planning ? (
        <form
          className="confirm stack"
          onSubmit={(event: FormEvent) => {
            event.preventDefault();
            meet.mutate(new Date(when).toISOString());
          }}
        >
          <div className="grid-2">
            <Field label={t("Date et heure")}>
              <TextInput type="datetime-local" required value={when} onChange={(e) => setWhen(e.target.value)} />
            </Field>
            <Field label={t("Lieu, lien ou téléphone")}>
              <TextInput maxLength={300} value={place} onChange={(e) => setPlace(e.target.value)} />
            </Field>
          </div>
          <div>
            <Button type="submit" busy={meet.isPending}>
              {t("Prévenir l'élève")}
            </Button>
          </div>
        </form>
      ) : null}
      <details>
        <summary>{t("Notes de suivi ({count})", { count: student.notes.length })}</summary>
        <div className="stack">
          <ul className="plain-list">
            {student.notes.map((one) => (
              <li key={one.id}>
                <span className="pre">{one.body}</span> <span className="muted small">{[one.author, formatDate(one.created_at, false)].filter(Boolean).join(" · ")}</span>{" "}
                {one.mine ? (
                  <button type="button" className="link-button" disabled={erase.isPending} onClick={() => erase.mutate(one.id)}>
                    {t("Effacer")}
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
          <form
            className="stack"
            onSubmit={(event: FormEvent) => {
              event.preventDefault();
              write.mutate();
            }}
          >
            <Field label={t("Nouvelle note")} hint={t("L'élève lit vos notes sur son profil.")}>
              <TextArea rows={2} required maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} />
            </Field>
            <div>
              <Button type="submit" variant="secondary" busy={write.isPending}>
                {t("Ajouter la note")}
              </Button>
            </div>
          </form>
        </div>
      </details>
      <Alert>{message(problem)}</Alert>
    </article>
  );
}

function FollowCard({ data }: { data: SchoolStudents }) {
  const [group, setGroup] = useState(0);
  const shown = data.followed.filter((student) => !group || student.group_id === group);
  return (
    <Card title={t("Suivi individuel ({count})", { count: data.followed.length })}>
      <div className="stack">
        <p className="muted small">{t("Seulement les élèves qui ont accepté ce suivi depuis leur profil. Vous voyez où ils en sont, jamais leur CV ni le nom des entreprises. Ceux que l'on n'a pas vus depuis longtemps sont en haut.")}</p>
        {data.groups.length && data.followed.length ? (
          <div className="chips" role="group" aria-label={t("Trier par groupe")}>
            {[{ id: 0, name: t("Tous") }, ...data.groups].map((one) => (
              <button key={one.id} type="button" className={`chip ${group === one.id ? "chip-on" : ""}`} aria-pressed={group === one.id} onClick={() => setGroup(one.id)}>
                {one.name}
              </button>
            ))}
          </div>
        ) : null}
        {data.followed.length === 0 ? (
          <Empty picture="people" title={t("Aucun élève n'a encore accepté.")}>
            <p className="muted">{t("Proposez-le en classe : l'élève coche « Accepter un suivi individuel » dans son profil, et peut arrêter quand il veut.")}</p>
          </Empty>
        ) : null}
        <div className="jobs">
          {shown.map((student) => (
            <Student key={student.id} student={student} groups={data.groups} />
          ))}
        </div>
      </div>
    </Card>
  );
}

/** Only once the administrator has approved the school. */
export function ApprovedSchool({ title, children }: { title: string; children: ReactNode }) {
  const { data } = useSchoolHome();
  if (!data) return <Loading />;
  if (data.school.status === "approved") return children;
  return (
    <div className="page">
      <h1>{title}</h1>
      <Alert kind="info">
        {t("Cette page s'ouvrira dès que l'administrateur aura validé votre école.")} <Link to="/">{t("Accueil")}</Link>
      </Alert>
    </div>
  );
}

function Students() {
  const { data, isLoading, error } = useStudents();
  if (isLoading) return <Loading />;
  if (!data) return <Alert>{message(error)}</Alert>;
  return (
    <div className="page">
      <h1>{t("Classes et suivi des élèves")}</h1>
      <FollowCard data={data} />
      <ImportCard invitations={data.invitations} />
      <GroupsCard groups={data.groups} />
    </div>
  );
}

export function StudentsPage() {
  return (
    <ApprovedSchool title={t("Classes et suivi des élèves")}>
      <Students />
    </ApprovedSchool>
  );
}
