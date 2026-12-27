import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { get, patch } from "../api/client";
import type { MyApplication } from "../api/company";
import type { ApplicationEntry, ControlCenter } from "../api/types";
import { ApplicationBoard } from "../components/ApplicationBoard";
import { Collapse } from "../components/Collapse";
import { CompanyApplications } from "../components/CompanyApplications";
import { Empty } from "../components/Empty";
import { FollowupPanel } from "../components/FollowupPanel";
import { InterviewPanel } from "../components/InterviewPanel";
import { useFormOptions } from "../components/SearchFields";
import { SavedOffers } from "../components/SaveOffer";
import { Stats } from "../components/Stats";
import { SelfApply } from "../components/SelfApply";
import { StatusSelect } from "../components/StatusSelect";
import { Alert, Button, Card, Select, TextArea } from "../components/ui";
import { downloadText } from "../lib/download";
import { formatDate } from "../lib/format";
import { useSlidingList } from "../lib/motion";
import { rich, t } from "../i18n";

function NotesEditor({ entry, describedBy }: { entry: ApplicationEntry; describedBy: string }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [notes, setNotes] = useState(entry.notes);
  // The button is replaced by the field, then comes back: the keyboard follows.
  const button = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  useEffect(() => {
    if (wasOpen.current && !open) button.current?.focus();
    wasOpen.current = open;
  }, [open]);
  const save = useMutation({
    mutationFn: () => patch(`/applications/${entry.result_id}`, { status: entry.application_status, notes }),
    onSuccess: () => {
      setOpen(false);
      queryClient.invalidateQueries({ queryKey: ["applications"] });
    },
  });
  if (!open) {
    return (
      <button
        ref={button}
        type="button"
        aria-describedby={describedBy}
        className="link-button pre"
        onClick={() => {
          setNotes(entry.notes); // may have changed since the page was opened
          setOpen(true);
        }}
      >
        {entry.notes ? t("Notes : {notes}", { notes: entry.notes }) : t("Ajouter une note")}
      </button>
    );
  }
  return (
    <div className="stack notes-editor">
      <TextArea rows={3} autoFocus aria-label={t("Notes")} value={notes} onChange={(e) => setNotes(e.target.value)} />
      <div className="row">
        <Button type="button" busy={save.isPending} onClick={() => save.mutate()}>
          {t("Enregistrer")}
        </Button>
        <Button type="button" variant="secondary" onClick={() => setOpen(false)}>
          {t("Annuler")}
        </Button>
      </div>
    </div>
  );
}

function ApplicationRow({ entry, due }: { entry: ApplicationEntry; due: boolean }) {
  const title = useId();
  const [following, setFollowing] = useState(false);
  const [preparing, setPreparing] = useState(false);
  const [applying, setApplying] = useState(false);
  const link = entry.job.apply_url || entry.job.url;
  const toSend = Boolean(link) && ["new", "saved"].includes(entry.application_status);
  return (
    <article className="app-row" aria-labelledby={title} data-key={entry.result_id}>
      <div className="app-main">
        <h3>
          <span id={title}>{entry.job.title || t("Offre")}</span>
          {due ? <span className="tag tag-warn">{t("À relancer")}</span> : null}
          {entry.application_method === "auto_refused" ? <span className="tag tag-warn">{t("E-mail refusé")}</span> : null}
        </h3>
        <p className="muted small">
          {[
            entry.job.company,
            entry.job.location,
            entry.status_updated_at ? formatDate(entry.status_updated_at, false) : "",
            t("score {score}", { score: entry.score }),
            entry.application_method === "auto_email" ? t("envoyée par DowsonBost") : "",
            entry.application_method === "auto_refused" ? t("le recruteur n'a rien reçu, postulez sur le site de l'offre") : "",
            entry.application_method === "auto_prepared" ? t("dossier prêt, à envoyer vous-même") : "",
            entry.applied_cv === "adapted" ? t("postulé avec le CV adapté") : "",
            entry.applied_cv === "original" ? t("postulé avec le CV d'origine") : "",
          ]
            .filter(Boolean)
            .join(" · ")}
        </p>
        <div className="row links">
          {due && !following ? (
            <button type="button" className="btn btn-secondary btn-small" aria-describedby={title} onClick={() => setFollowing(true)}>
              {t("Relancer")}
            </button>
          ) : null}
          {link ? (
            <a href={link} target="_blank" rel="noopener noreferrer" aria-describedby={title}>
              {t("Voir l'offre")}
            </a>
          ) : null}
          {toSend ? (
            <button type="button" className="btn btn-secondary btn-small" aria-describedby={title} aria-expanded={applying} onClick={() => setApplying((v) => !v)}>
              {t("Postuler moi-même")}
            </button>
          ) : null}
          <button type="button" className="link-button" aria-describedby={title} aria-expanded={preparing} onClick={() => setPreparing((v) => !v)}>
            {preparing ? t("Masquer l'entretien") : t("Préparer l'entretien")}
          </button>
          <NotesEditor entry={entry} describedBy={title} />
        </div>
        {due && following ? <FollowupPanel resultId={entry.result_id} onClose={() => setFollowing(false)} /> : null}
        <Collapse open={toSend && applying}>
          <SelfApply resultId={entry.result_id} link={link} onClose={() => setApplying(false)} />
        </Collapse>
        <Collapse open={preparing}>
          <InterviewPanel resultId={entry.result_id} />
        </Collapse>
      </div>
      <div className="app-side">
        <StatusSelect resultId={entry.result_id} status={entry.application_status} notes={entry.notes} describedBy={title} />
      </div>
    </article>
  );
}

/** Remembers the display chosen on this device. */
const BOARD_KEY = "dowsonbost.board";

export function ApplicationsPage() {
  const applications = useQuery({
    queryKey: ["applications"],
    queryFn: () => get<{ applications: ApplicationEntry[] }>("/applications").then((r) => r.applications),
  });
  const center = useQuery({
    queryKey: ["control-center"],
    queryFn: () => get<ControlCenter>("/applications/control-center"),
  });
  const followups = useQuery({
    queryKey: ["applications", "followups"],
    queryFn: () => get<{ applications: ApplicationEntry[] }>("/applications/followups").then((r) => r.applications),
  });
  const company = useQuery({
    queryKey: ["company-applications"],
    queryFn: () => get<{ applications: MyApplication[] }>("/company-applications").then((r) => r.applications),
  });
  const statuses = useFormOptions().data?.application_statuses ?? [];
  const [statusFilter, setStatusFilter] = useState("all");
  const [csvError, setCsvError] = useState("");
  const [board, setBoard] = useState(() => localStorage.getItem(BOARD_KEY) === "1");
  const list = useSlidingList<HTMLDivElement>();

  function showBoard(on: boolean) {
    localStorage.setItem(BOARD_KEY, on ? "1" : "0");
    setBoard(on);
  }

  const visible = useMemo(
    () => (applications.data ?? []).filter((a) => statusFilter === "all" || a.application_status === statusFilter),
    [applications.data, statusFilter],
  );
  const steps = statuses
    .map((s) => ({ ...s, count: (applications.data ?? []).filter((a) => a.application_status === s.value).length }))
    .filter((s) => s.count > 0);
  const columns = statuses.filter((s) => !["new", "archived"].includes(s.value));
  const followupIds = new Set((followups.data ?? []).map((a) => a.result_id));

  async function exportCsv() {
    setCsvError("");
    try {
      const { csv } = await get<{ csv: string }>("/applications/csv");
      downloadText("dowsonbost-candidatures.csv", csv, "text/csv;charset=utf-8");
    } catch (err) {
      setCsvError(err instanceof Error ? err.message : t("Export impossible."));
    }
  }

  const c = center.data;
  return (
    <div className="page">
      <h1>{t("Candidatures")}</h1>

      {c ? (
        <Stats
          items={[
            { icon: "send", value: c.applied, label: t("candidatures envoyées") },
            { icon: "clock", value: c.waiting, label: t("en attente de réponse") },
            { icon: "chat", value: c.response_rate, label: t("taux de réponse"), format: (rate) => t("{rate} %", { rate }) },
            { icon: "reply", value: c.followup, label: t("à relancer") },
          ]}
        />
      ) : null}

      <Card
        title={t("Mes candidatures ({count})", { count: applications.data?.length ?? 0 })}
        actions={
          <div className="row">
            <div className="switch" data-voice="display" role="group" aria-label={t("Affichage")}>
              {[false, true].map((asBoard) => (
                <button key={String(asBoard)} type="button" aria-pressed={board === asBoard} onClick={() => showBoard(asBoard)}>
                  {asBoard ? t("Tableau") : t("Liste")}
                </button>
              ))}
            </div>
            <Select disabled={board} aria-label={t("Filtrer par statut")} value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="all">{t("Tous les statuts")}</option>
              {statuses.map((s) => (
                <option key={s.value} value={s.value}>
                  {s.label}
                </option>
              ))}
            </Select>
            <Button type="button" variant="secondary" onClick={exportCsv}>
              {t("Exporter en CSV")}
            </Button>
          </div>
        }
      >
        <Alert>{csvError}</Alert>
        {!board && steps.length > 1 ? (
          <div className="pipeline" role="group" aria-label={t("Répartition par statut")}>
            {steps.map((s) => (
              <button
                key={s.value}
                type="button"
                className={`pipeline-step status-${s.value}`}
                style={{ flexGrow: s.count }}
                aria-pressed={statusFilter === s.value}
                onClick={() => setStatusFilter(statusFilter === s.value ? "all" : s.value)}
              >
                <strong>{s.count}</strong> <span>{s.label}</span>
              </button>
            ))}
          </div>
        ) : null}
        {applications.isLoading ? <p className="muted">{t("Chargement…")}</p> : null}
        {applications.error ? <Alert>{(applications.error as Error).message}</Alert> : null}
        {applications.data?.length === 0 ? (
          <Empty picture="applications" title={t("Aucune candidature pour l'instant.")}>
            <p className="muted">
              {rich("Marquez une offre « Postulé » depuis {link} : vous suivrez ici chaque réponse.", {
                link: <Link to="/analyse">{t("vos analyses")}</Link>,
              })}
            </p>
          </Empty>
        ) : !board && applications.data && visible.length === 0 ? (
          <Empty picture="search" title={t("Aucune candidature avec ce statut.")}>
            <Button type="button" variant="secondary" onClick={() => setStatusFilter("all")}>
              {t("Voir toutes les candidatures")}
            </Button>
          </Empty>
        ) : null}
        {board && applications.data?.length ? <ApplicationBoard applications={applications.data} statuses={columns} /> : null}
        <div className="app-list" ref={list} hidden={board} data-voice={visible.length ? "applications" : undefined}>
          {visible.map((entry) => (
            <ApplicationRow key={entry.result_id} entry={entry} due={followupIds.has(entry.result_id)} />
          ))}
        </div>
      </Card>
      <Alert>{company.error instanceof Error ? company.error.message : ""}</Alert>
      <SavedOffers />
      <CompanyApplications applications={company.data ?? []} />
    </div>
  );
}
