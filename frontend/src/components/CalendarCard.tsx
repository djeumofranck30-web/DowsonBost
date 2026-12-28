import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { get, put } from "../api/client";
import { t } from "../i18n";
import { Alert, Button, Field, FoldCard, TextInput } from "./ui";

/** Private address that Google, Outlook or Apple reads again by itself. */
export function CalendarCard() {
  const queryClient = useQueryClient();
  const key = ["calendar"];
  const { data } = useQuery({ queryKey: key, queryFn: () => get<{ url: string }>("/me/calendar") });
  const [copied, setCopied] = useState(false);
  const change = useMutation({
    mutationFn: (enabled: boolean) => put<{ url: string }>("/me/calendar", { enabled }),
    onSuccess: (answer) => {
      setCopied(false);
      queryClient.setQueryData(key, answer);
    },
  });
  const url = data?.url ?? "";
  const live = url.replace(/^https?:/, "webcal:");
  const name = "DowsonBost";
  return (
    <FoldCard title={t("Synchroniser mon agenda")} summary={t("Google Agenda, Outlook, Apple")}>
      <div className="stack">
        <p>{t("Vos rendez-vous de DowsonBost apparaissent dans votre agenda, et suivent les changements de date et les annulations.")}</p>
        {url ? (
          <>
            <div className="row">
              <a className="btn btn-primary" href={`https://calendar.google.com/calendar/render?${new URLSearchParams({ cid: live })}`} target="_blank" rel="noopener noreferrer">
                {t("Ajouter à Google Agenda")}
              </a>
              <a className="btn btn-secondary" href={`https://outlook.live.com/calendar/0/addfromweb?${new URLSearchParams({ url, name })}`} target="_blank" rel="noopener noreferrer">
                {t("Ajouter à Outlook")}
              </a>
              <a className="btn btn-secondary" href={live}>
                {t("Ajouter à Apple Calendrier")}
              </a>
            </div>
            <Field label={t("Adresse de votre agenda")} hint={t("Pour un autre logiciel. Gardez-la pour vous : elle montre vos rendez-vous à qui la connaît.")}>
              <TextInput readOnly value={url} onFocus={(event) => event.target.select()} />
            </Field>
            <p className="muted small">{t("Google et Outlook relisent cette adresse quand ils le décident, parfois après quelques heures. Un changement de dernière minute vous arrive aussi par e-mail.")}</p>
            <div className="row links">
              <button type="button" className="link-button" onClick={() => navigator.clipboard?.writeText(url).then(() => setCopied(true), () => undefined)}>
                <span aria-live="polite">{copied ? t("Lien copié") : t("Copier le lien")}</span>
              </button>
              <button type="button" className="link-button" disabled={change.isPending} onClick={() => change.mutate(true)}>
                {t("Changer d'adresse")}
              </button>
              <button type="button" className="link-button" disabled={change.isPending} onClick={() => change.mutate(false)}>
                {t("Arrêter la synchronisation")}
              </button>
            </div>
          </>
        ) : (
          <div>
            <Button type="button" busy={change.isPending} onClick={() => change.mutate(true)}>
              {t("Activer")}
            </Button>
          </div>
        )}
        <Alert>{change.error instanceof Error ? change.error.message : ""}</Alert>
      </div>
    </FoldCard>
  );
}
