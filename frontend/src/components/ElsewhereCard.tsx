import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";
import { Link } from "react-router-dom";
import { post } from "../api/client";
import type { ElsewhereOffer } from "../api/company";
import { t } from "../i18n";
import { celebrate } from "../lib/confetti";
import { formatDate } from "../lib/format";
import { returnLater } from "../lib/returnTo";
import { AutoApply } from "./AutoApply";
import { Collapse } from "./Collapse";
import { Icon } from "./Icon";
import { CompanyLogo } from "./OfferImage";
import { OfferTags } from "./OfferTags";
import { StatusSelect } from "./StatusSelect";
import { Alert } from "./ui";

export interface TrackedOffer {
  title: string;
  company?: string;
  location?: string;
  url?: string;
  source?: string;
  contract_type?: string;
  published_at?: string;
  /** Text of the offer, when it was read on its page. */
  description?: string;
  status: string;
  applied_on?: string;
  notes?: string;
}

/** Adds an offer found elsewhere to « Candidatures ». */
export function useTrackOffer() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (offer: TrackedOffer) => post<{ result_id: number; status: string }>("/applications/tracked", offer),
    onSuccess: (_, { status }) => {
      if (status !== "saved") celebrate();
      for (const key of [["applications"], ["control-center"], ["workspace"], ["today"]]) queryClient.invalidateQueries({ queryKey: key });
    },
  });
}

function Summary({ offer, titleId }: { offer: ElsewhereOffer; titleId: string }) {
  const { title, company, location, source, contract_type, published_at } = offer;
  return (
    <div className="job-head">
      <CompanyLogo company={{ name: company }} size={48} />
      <div className="job-main">
        <h3 id={titleId}>{title}</h3>
        <p className="muted">{[company, location, contract_type ? t(contract_type) : ""].filter(Boolean).join(" · ")}</p>
        <p className="muted small">
          {published_at ? `${t("publiée le {date}", { date: formatDate(published_at, false) })} · ` : ""}
          {source}
        </p>
        <OfferTags offer={offer} accessible={offer.accessible} place={location} />
      </div>
    </div>
  );
}

/** The same before signing in. The new account comes back to this offer, found by its own words. */
export function VisitorElsewhereCard({ offer }: { offer: ElsewhereOffer }) {
  const title = useId();
  const words = (text: string) => text.slice(0, 160); // the longest search the server reads
  const back = new URLSearchParams({ title: words(offer.title), company: words(offer.company), place: words(offer.location) });
  return (
    <article className="job" aria-labelledby={title}>
      <Summary offer={offer} titleId={title} />
      <div className="row links">
        <Link className="btn btn-primary btn-small" to="/inscription" aria-describedby={title} onClick={() => returnLater(`/emplois?${back}#offres`)}>
          {t("Créer un compte pour postuler")}
        </Link>
      </div>
    </article>
  );
}

/** An offer of a career site: read, and applied to, over there. Followed here. */
export function ElsewhereCard({ offer }: { offer: ElsewhereOffer }) {
  const title = useId();
  const [opened, setOpened] = useState(false);
  const [applying, setApplying] = useState(false);
  const track = useTrackOffer();
  const resultId = offer.result_id ?? track.data?.result_id;
  const status = offer.application_status || track.data?.status || "";
  const followed = Boolean(resultId) && !["", "new", "archived"].includes(status);
  const { title: name, company, location, url, source, contract_type, published_at } = offer;
  const add = (next: string) => track.mutate({ title: name, company, location, url, source, contract_type, published_at, status: next });
  const toSend = ["", "new", "saved"].includes(status);
  // The offer goes to « Candidatures » first: the letter, the CV and the e-mail are kept there.
  const applyNow = () => {
    if (track.isPending) return;
    if (!resultId) add("saved");
    setApplying((open) => !open);
  };
  return (
    <article className="job" aria-labelledby={title}>
      <Summary offer={offer} titleId={title} />
      {opened && !followed ? (
        <div className="confirm row" role="status">
          <span>{t("Avez-vous postulé sur ce site ?")}</span>
          <button type="button" className="btn btn-primary btn-small" aria-describedby={title} aria-disabled={track.isPending} onClick={() => track.isPending || add("applied")}>
            {t("Oui, j'ai postulé")}
          </button>
          <button type="button" className="link-button" onClick={() => setOpened(false)}>
            {t("Pas encore")}
          </button>
        </div>
      ) : null}
      <div className="row links">
        {toSend || applying ? (
          <button
            type="button"
            className={`btn btn-small ${applying ? "btn-secondary" : "btn-primary"}`}
            aria-describedby={title}
            aria-expanded={applying}
            aria-disabled={track.isPending}
            onClick={applyNow}
          >
            {applying ? t("Fermer") : t("Postuler automatiquement")}
          </button>
        ) : null}
        <a
          className="btn btn-secondary btn-small"
          href={url}
          target="_blank"
          rel="noopener noreferrer"
          onClick={() => setOpened(true)}
          aria-label={t("Voir sur le site d'origine : {title} (nouvel onglet)", { title: name })}
        >
          {t("Voir sur le site d'origine")} ↗
        </a>
        {followed && resultId ? (
          <div className="job-status">
            <StatusSelect resultId={resultId} status={status} describedBy={title} invalidate={[["offer-search"]]} />
          </div>
        ) : (
          <>
            <button
              type="button"
              className="btn btn-secondary btn-small save-offer"
              aria-label={t("Enregistrer : {title}", { title: name })}
              aria-disabled={track.isPending}
              onClick={() => track.isPending || add("saved")}
            >
              <Icon name="bookmark" size={18} />
              {t("Enregistrer")}
            </button>
            {opened ? null : (
              <button type="button" className="link-button" aria-describedby={title} aria-disabled={track.isPending} onClick={() => track.isPending || add("applied")}>
                {t("J'ai postulé")}
              </button>
            )}
          </>
        )}
      </div>
      <Collapse open={applying && Boolean(resultId)}>{resultId ? <AutoApply resultId={resultId} /> : null}</Collapse>
      <Alert>{track.error instanceof Error ? track.error.message : ""}</Alert>
    </article>
  );
}
