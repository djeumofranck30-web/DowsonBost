import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { del } from "../../api/client";
import { SEARCH_STATUSES, usePool, type PoolPerson } from "../../api/company";
import { WriteButton } from "../../components/CandidateList";
import { Empty } from "../../components/Empty";
import { PoolForm, usePoolAccess } from "../../components/KeepInPool";
import { Alert, Card, Loading } from "../../components/ui";
import { t } from "../../i18n";
import { formatDate } from "../../lib/format";

function Person({ person, write }: { person: PoolPerson; write: boolean }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState<"" | "edit" | "remove">("");
  const remove = useMutation({
    mutationFn: () => del(`/company/pool/${person.id}`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["company", "pool"] }),
  });
  return (
    <article className="job">
      <div className="job-main">
        <h3>
          {[person.name, person.title].filter(Boolean).join(" · ")}
          {person.due ? <span className="tag tag-warn">{t("À recontacter")}</span> : null}
          {SEARCH_STATUSES[person.search_status] ? <span className="tag">{t(SEARCH_STATUSES[person.search_status])}</span> : null}
        </h3>
        <p className="muted small">
          {[
            t("Gardé le {date}", { date: formatDate(person.added_at, false) }),
            person.author,
            person.remind_on ? t("rappel le {date}", { date: formatDate(person.remind_on, false) }) : "",
            person.last_message_at ? t("dernier message le {date}", { date: formatDate(person.last_message_at, false) }) : "",
          ]
            .filter(Boolean)
            .join(" · ")}
        </p>
      </div>
      {person.note ? <p className="pre">{person.note}</p> : null}
      {person.tags.length ? (
        <div className="chips">
          {person.tags.map((tag) => (
            <span className="tag tag-flat" key={tag}>
              {tag}
            </span>
          ))}
        </div>
      ) : null}
      {person.reachable ? null : <p className="muted small">{t("Cette personne ne souhaite plus être contactée pour le moment.")}</p>}
      <div className="row links">
        {person.reachable && write ? <WriteButton candidateId={person.id} label={person.conversation_id ? t("Reprendre la conversation") : t("Écrire")} /> : null}
        {person.offer_id ? <Link to={`/offres/${person.offer_id}`}>{t("Voir sa candidature")}</Link> : null}
        {write && !open ? (
          <>
            <button type="button" className="link-button" aria-label={t("Modifier la fiche de {name}", { name: person.name })} onClick={() => setOpen("edit")}>
              {t("Modifier")}
            </button>
            <button type="button" className="link-button" aria-label={t("Retirer {name} du vivier", { name: person.name })} onClick={() => setOpen("remove")}>
              {t("Retirer")}
            </button>
          </>
        ) : null}
        {open === "remove" ? (
          <>
            <button type="button" className="btn btn-danger btn-small" disabled={remove.isPending} onClick={() => remove.mutate()}>
              {t("Confirmer le retrait")}
            </button>
            <button type="button" className="link-button" onClick={() => setOpen("")}>
              {t("Annuler")}
            </button>
          </>
        ) : null}
      </div>
      <Alert>{remove.error instanceof Error ? remove.error.message : ""}</Alert>
      {open === "edit" ? <PoolForm candidateId={person.id} person={person} onDone={() => setOpen("")} /> : null}
    </article>
  );
}

/** Good profiles for whom there was no job yet. */
export function PoolPage() {
  const { data, isLoading, error } = usePool();
  const { write } = usePoolAccess();
  const [tag, setTag] = useState("");
  if (isLoading) return <Loading />;
  const tags = [...new Set(data?.flatMap((person) => person.tags))].sort((a, b) => a.localeCompare(b));
  const shown = data?.filter((person) => !tag || person.tags.includes(tag)) ?? [];
  return (
    <div className="page">
      <h1>{t("Vivier de candidats")}</h1>
      <p className="muted">
        {t("Les bons profils que vous n'avez pas pu recruter cette fois. Chaque personne est prévenue, peut se retirer à tout moment, et sort du vivier après deux ans.")}
      </p>
      <Alert>{error instanceof Error ? error.message : ""}</Alert>
      {tags.length ? (
        <div className="chips" role="group" aria-label={t("Trier par étiquette")}>
          {["", ...tags].map((one) => (
            <button key={one} type="button" className={`chip ${tag === one ? "chip-on" : ""}`} aria-pressed={tag === one} onClick={() => setTag(one)}>
              {one || t("Toutes")}
            </button>
          ))}
        </div>
      ) : null}
      {data?.length === 0 ? (
        <Card>
          <Empty picture="people" title={t("Votre vivier est vide.")}>
            <p className="muted">{t("Dans une candidature ou une recherche, choisissez « Garder pour plus tard ».")}</p>
            <Link className="btn btn-primary" to="/candidats">
              {t("Rechercher des candidats")}
            </Link>
          </Empty>
        </Card>
      ) : (
        <div className="jobs">
          {shown.map((person) => (
            <Person key={person.id} person={person} write={write} />
          ))}
        </div>
      )}
    </div>
  );
}
