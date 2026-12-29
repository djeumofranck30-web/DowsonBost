import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { useStoreAgreement, type Agreement, type Blank } from "../api/agreement";
import { del, post, postForFile, put } from "../api/client";
import { useSchoolHome, useStudents } from "../api/school";
import { t } from "../i18n";
import { ASK, DATES, FIELD_NAMES, GROUPS, LONG } from "../lib/agreement";
import { downloadBlob } from "../lib/download";
import { Alert, Button, Card, Field, FileDrop, Select, TextArea, TextInput } from "./ui";

const problem = (error: unknown) => (error instanceof Error ? error.message : "");

/** The words of the document around one blank, and what goes in it. */
function BlankChoice({ blank, section, onChange }: { blank: Blank; section: string; onChange: (change: Partial<Blank>) => void }) {
  return (
    <li className="blank">
      {section ? <h3>{section}</h3> : null}
      <p>
        {blank.before} <mark>{blank.written || "……"}</mark> {blank.after}
      </p>
      <div className="stack">
        <Select
          aria-label={t("À écrire après « {text} »", { text: blank.before.slice(-60) || blank.written })}
          value={blank.field}
          onChange={(event) => onChange({ field: event.target.value })}
        >
          <option value="">{t("Laisser tel quel")}</option>
          <option value={ASK}>{t("Autre : me le demander à chaque stage")}</option>
          {GROUPS.map((group) => (
            <optgroup key={group.title} label={t(group.title)}>
              {Object.entries(group.fields).map(([key, name]) => (
                <option key={key} value={key}>
                  {t(name)}
                </option>
              ))}
            </optgroup>
          ))}
        </Select>
        {blank.field === ASK ? (
          <Field label={t("Nom de cette information")}>
            <TextInput maxLength={120} value={blank.label} onChange={(event) => onChange({ label: event.target.value })} />
          </Field>
        ) : null}
      </div>
    </li>
  );
}

function BlankList({ blanks, change }: { blanks: Blank[]; change: (id: number, value: Partial<Blank>) => void }) {
  return (
    <ul className="blanks">
      {blanks.map((blank, index) => (
        <BlankChoice
          key={blank.id}
          blank={blank}
          section={blank.section !== blanks[index - 1]?.section ? blank.section : ""}
          onChange={(value) => change(blank.id, value)}
        />
      ))}
    </ul>
  );
}

function AgreementCheck({ agreement, onDone }: { agreement: Agreement; onDone: () => void }) {
  const store = useStoreAgreement();
  const [blanks, setBlanks] = useState(agreement.blanks);
  // By what was found first: a line does not jump away once it is changed.
  const known = new Set(agreement.blanks.filter((blank) => blank.field).map((blank) => blank.id));
  const others = blanks.filter((blank) => !known.has(blank.id));
  const save = useMutation({
    mutationFn: () =>
      put<{ agreement: Agreement }>("/school/agreement", {
        updated_at: agreement.updated_at,
        blanks: blanks.map(({ id, field, label }) => ({ id, field, label })),
      }),
    onSuccess: (answer) => {
      store(answer);
      onDone();
    },
  });
  const change = (id: number, value: Partial<Blank>) => setBlanks(blanks.map((blank) => (blank.id === id ? { ...blank, ...value } : blank)));
  return (
    <div className="stack">
      {agreement.by_ai === false ? (
        <Alert kind="info">{t("DowsonBost n'a pas pu utiliser l'IA cette fois. Les cases ont été reconnues avec les mots autour : vérifiez-les avec soin.")}</Alert>
      ) : null}
      <p>{t("Vérifiez ce qui sera écrit dans chaque case. Vous ne le faites qu'une fois. Le texte de votre convention ne change pas.")}</p>
      <BlankList blanks={blanks.filter((blank) => known.has(blank.id))} change={change} />
      {others.length ? (
        <details className="more-blanks">
          <summary>{t("Autres cases, laissées telles quelles ({count})", { count: others.length })}</summary>
          <BlankList blanks={others} change={change} />
        </details>
      ) : null}
      <Alert>{problem(save.error)}</Alert>
      <div>
        <Button type="button" busy={save.isPending} onClick={() => save.mutate()}>
          {t("Valider mon modèle")}
        </Button>
      </div>
    </div>
  );
}

/** The school puts its own agreement, then says once what goes in each blank. */
export function AgreementModel({ agreement }: { agreement: Agreement | null }) {
  const store = useStoreAgreement();
  const [again, setAgain] = useState(false);
  const send = useMutation({
    mutationFn: (file: File) => {
      const body = new FormData();
      body.append("file", file);
      return post<{ agreement: Agreement }>("/school/agreement", body);
    },
    onSuccess: (answer) => {
      setAgain(false);
      store(answer);
    },
  });
  const remove = useMutation({ mutationFn: () => del("/school/agreement"), onSuccess: () => store({ agreement: null }) });
  const checking = agreement && (!agreement.checked || again);
  const drop = (
    <FileDrop
      text={send.isPending ? t("Lecture de votre convention… Cela prend quelques secondes.") : t("Déposez votre convention vierge, au format Word (.docx)")}
      aria-label={t("Convention de votre école")}
      accept=".docx"
      disabled={send.isPending}
      onChange={(event) => {
        const file = event.target.files?.[0];
        event.target.value = "";
        if (file) send.mutate(file);
      }}
    />
  );
  return (
    <Card title={t("La convention de votre école")}>
      <div className="stack">
        {agreement ? (
          <p>
            <strong>{agreement.filename}</strong>{" "}
            {agreement.checked ? <span className="tag">{t("Modèle validé")}</span> : <span className="tag tag-warn">{t("À vérifier")}</span>}
          </p>
        ) : (
          <>
            <p>{t("Gardez votre propre convention : DowsonBost remplit les cases vides et ne change pas un mot du texte.")}</p>
            {drop}
            <p className="muted small">
              {t("DowsonBost lit les mots autour des cases avec l'aide de l'IA pour les reconnaître : déposez un modèle vierge, sans le nom d'un élève. Les cases sont des pointillés, des [crochets] ou des cellules vides.")}
            </p>
          </>
        )}
        {checking ? <AgreementCheck key={agreement.updated_at} agreement={agreement} onDone={() => setAgain(false)} /> : null}
        <Alert>{problem(send.error ?? remove.error)}</Alert>
        {agreement ? (
          <details className="more-blanks">
            <summary>{t("Changer ou retirer ce modèle")}</summary>
            <div className="stack">
              {drop}
              <div className="row">
                {checking ? null : (
                  <Button type="button" variant="secondary" onClick={() => setAgain(true)}>
                    {t("Revoir les cases")}
                  </Button>
                )}
                <Button type="button" variant="danger" busy={remove.isPending} onClick={() => remove.mutate()}>
                  {t("Retirer le modèle")}
                </Button>
              </div>
            </div>
          </details>
        ) : null}
      </div>
    </Card>
  );
}

/** One internship: only what the agreement of this school asks for. `known`: typed above already. */
export function AgreementForm({ agreement, known }: { agreement: Agreement; known: Record<string, string> }) {
  const home = useSchoolHome().data?.school;
  const students = (useStudents(home?.status === "approved").data?.followed ?? []).filter((student) => student.name);
  const [typed, setTyped] = useState<Record<string, string>>({});
  const values: Record<string, string> = { ...known, ...typed };
  const print = useMutation({
    mutationFn: () => postForFile("/school/agreement/document", { values }),
    onSuccess: ({ blob, filename }) => downloadBlob(filename, blob),
  });
  const used = new Set(agreement.blanks.map((blank) => blank.field));
  // The server puts the two together: not asked twice.
  if (used.has("student_first_name") && used.has("student_last_name")) used.delete("student_name");
  const asked = [...new Set(agreement.blanks.filter((blank) => blank.field === ASK).map((blank) => blank.label))];
  const choose = (id: string) => {
    const student = students.find((one) => String(one.id) === id);
    if (!student) return;
    const [first, ...rest] = student.name.split(" ");
    const place = student.placement;
    setTyped({
      ...typed,
      ...(used.has("student_name") ? { student_name: student.name } : {}),
      student_first_name: first,
      student_last_name: rest.join(" "),
      ...(place ? { company: place.company, tutor: place.tutor_name, tutor_role: place.tutor_role, starts_on: place.starts_on } : {}),
      ...(place?.ends_on ? { ends_on: place.ends_on } : {}),
    });
  };
  const field = (key: string, name: string) => {
    const common = { value: values[key] ?? "", onChange: (event: { target: { value: string } }) => setTyped({ ...typed, [key]: event.target.value }) };
    return (
      <Field key={key} label={name}>
        {LONG.includes(key) ? <TextArea rows={3} maxLength={3000} {...common} /> : <TextInput type={DATES.includes(key) ? "date" : "text"} maxLength={400} {...common} />}
      </Field>
    );
  };
  return (
    <Card title={t("2. Remplir votre convention")}>
      <div className="stack">
        <p className="muted">{t("Tout est facultatif : une case sans réponse reste vide dans le document, à compléter à la main.")}</p>
        {students.length ? (
          <Field label={t("Partir d'un élève suivi")} hint={t("Son nom, et son entreprise s'il l'a indiquée")}>
            <Select defaultValue="" onChange={(event) => choose(event.target.value)}>
              <option value="">{t("Choisir un élève")}</option>
              {students.map((student) => (
                <option key={student.id} value={student.id}>
                  {student.name}
                </option>
              ))}
            </Select>
          </Field>
        ) : null}
        {GROUPS.map((group) => {
          const keys = Object.keys(group.fields).filter((key) => used.has(key));
          return keys.length ? (
            <div className="stack" key={group.title}>
              <h3>{t(group.title)}</h3>
              <div className="grid-2">{keys.map((key) => field(key, t(FIELD_NAMES[key])))}</div>
            </div>
          ) : null;
        })}
        {asked.length ? (
          <div className="stack">
            <h3>{t("Propre à votre école")}</h3>
            <div className="grid-2">{asked.map((label) => field(`${ASK}:${label}`, label))}</div>
          </div>
        ) : null}
        <p className="muted small">
          {t("Relisez le document avant de le faire signer.")} {t("DowsonBost ne garde rien de ce que vous tapez ici.")}
        </p>
        <Alert>{problem(print.error)}</Alert>
        {print.isSuccess ? <Alert kind="success">{t("Votre convention est téléchargée.")}</Alert> : null}
        <div>
          <Button type="button" busy={print.isPending} onClick={() => print.mutate()}>
            {t("Télécharger la convention (Word)")}
          </Button>
        </div>
      </div>
    </Card>
  );
}
