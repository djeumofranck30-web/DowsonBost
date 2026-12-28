import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { post, put } from "../../api/client";
import type { SchoolHome } from "../../api/school";
import { Alert, Button, Card, Field, TextInput } from "../../components/ui";
import { t } from "../../i18n";
import { formatDate } from "../../lib/format";

const refresh = { queryKey: ["school"] };

/** Who may use the link: the students with an address of the school enter at once, the others ask. */
export function SchoolDomains({ domains = [], suggested_domain = "" }: Pick<SchoolHome, "domains" | "suggested_domain">) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(domains.join(", ") || suggested_domain);
  const save = useMutation({
    mutationFn: () => put<{ domains: string[] }>("/school/email-domains", { domains: text.split(/[\s,;]+/).filter(Boolean) }),
    onSuccess: async (saved) => {
      setText(saved.domains.join(", "));
      await queryClient.invalidateQueries(refresh);
      setEditing(false);
    },
  });
  if (domains.length > 0 && !editing) {
    return (
      <p>
        {t("Les adresses en {domains} entrent tout de suite. Les autres élèves vous envoient une demande.", { domains: domains.map((name) => `@${name}`).join(", ") })}{" "}
        <button type="button" className="link-button" onClick={() => setEditing(true)}>
          {t("Changer les adresses")}
        </button>
      </p>
    );
  }
  return (
    <form
      className="stack"
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        save.mutate();
      }}
    >
      <Field
        label={t("Fin des adresses e-mail de vos élèves")}
        hint={t("Par exemple cfa-ateliers.fr. Ces élèves entrent tout de suite avec un code. Vos élèves n'en ont pas ? Laissez vide : chacun vous envoie une demande.")}
      >
        <TextInput value={text} autoCapitalize="none" spellCheck={false} onChange={(event) => setText(event.target.value)} />
      </Field>
      <div className="row">
        <Button type="submit" variant="secondary" busy={save.isPending}>
          {t("Enregistrer")}
        </Button>
        {editing ? (
          <Button type="button" variant="secondary" onClick={() => setEditing(false)}>
            {t("Annuler")}
          </Button>
        ) : null}
      </div>
      <Alert>{save.error instanceof Error ? save.error.message : ""}</Alert>
    </form>
  );
}

/** Students without an address of the school. */
export function SchoolRequests({ requests = [] }: Pick<SchoolHome, "requests">) {
  const queryClient = useQueryClient();
  const answer = useMutation({
    mutationFn: (body: { students: number[]; accept: boolean }) => post<{ answered: number }>("/school/requests", body),
    onSuccess: () => queryClient.invalidateQueries(refresh),
  });
  if (!requests.length) return null;
  const everyone = requests.map(({ id }) => id);
  return (
    <Card title={t("Demandes d'élèves ({count})", { count: requests.length })}>
      <div className="stack">
        <p>{t("Ces élèves n'ont pas d'adresse de votre école. Acceptez seulement ceux que vous reconnaissez.")}</p>
        <ul className="team students">
          {requests.map(({ id, name, asked_at }) => (
            <li className="app-row" key={id}>
              <div className="app-main">
                <h3>{name}</h3>
                <p className="muted small">{t("Demande du {date}", { date: formatDate(asked_at, false) })}</p>
              </div>
              <div className="row">
                <Button type="button" className="btn btn-primary btn-small" busy={answer.isPending} aria-label={t("Accepter : {name}", { name })} onClick={() => answer.mutate({ students: [id], accept: true })}>
                  {t("Accepter")}
                </Button>
                <Button type="button" className="btn btn-secondary btn-small" busy={answer.isPending} aria-label={t("Refuser : {name}", { name })} onClick={() => answer.mutate({ students: [id], accept: false })}>
                  {t("Refuser")}
                </Button>
              </div>
            </li>
          ))}
        </ul>
        {requests.length > 1 ? (
          <div>
            <Button type="button" variant="secondary" busy={answer.isPending} onClick={() => answer.mutate({ students: everyone, accept: true })}>
              {t("Accepter les {count} demandes", { count: requests.length })}
            </Button>
          </div>
        ) : null}
        <Alert>{answer.error instanceof Error ? answer.error.message : ""}</Alert>
      </div>
    </Card>
  );
}
