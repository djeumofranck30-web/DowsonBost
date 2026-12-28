import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { del, put } from "../api/client";
import { offerPath, useSavedOffers, type SavedOffer } from "../api/company";
import { useAuth } from "../auth/AuthContext";
import { t } from "../i18n";
import { sparkle } from "../lib/confetti";
import { formatDate } from "../lib/format";
import { Icon } from "./Icon";
import { Alert, Card } from "./ui";

function useSaveChange(offerId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (save: boolean) => (save ? put : del)(`/me/saved-offers/${offerId}`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["saved-offers"] }),
  });
}

/** Keeps an offer for later. For candidates only. */
export function SaveOffer({ offer }: { offer: { id: number; title: string } }) {
  const candidate = useAuth().user?.account_type === "candidate";
  const { data } = useSavedOffers(candidate);
  const change = useSaveChange(offer.id);
  if (!candidate || !data) return null;
  const saved = data.offers.some(({ id }) => id === offer.id);
  return (
    <>
      <button
        type="button"
        className={`btn btn-secondary btn-small save-offer ${saved ? "save-offer-on" : ""}`}
        aria-label={saved ? t("Ne plus garder : {title}", { title: offer.title }) : t("Enregistrer : {title}", { title: offer.title })}
        aria-pressed={saved}
        aria-disabled={change.isPending}
        onClick={({ currentTarget }) => change.isPending || change.mutate(!saved, { onSuccess: () => saved || sparkle(currentTarget) })}
      >
        <Icon name="bookmark" size={18} />
        {saved ? t("Enregistrée") : t("Enregistrer")}
      </button>
      <Alert>{change.error instanceof Error ? change.error.message : ""}</Alert>
    </>
  );
}

function SavedRow({ offer }: { offer: SavedOffer }) {
  const change = useSaveChange(offer.id);
  return (
    <div className="app-row">
      <div className="app-main">
        <h3>
          {offer.online ? <Link to={offerPath(offer)}>{offer.title}</Link> : offer.title}
          {offer.online ? null : <span className="tag tag-warn">{t("Plus en ligne")}</span>}
        </h3>
        <p className="muted small">
          {[
            offer.company,
            t("enregistrée le {date}", { date: formatDate(offer.created_at, false) }),
            offer.closes_on ? t("à pourvoir avant le {date}", { date: formatDate(offer.closes_on, false) }) : "",
          ]
            .filter(Boolean)
            .join(" · ")}
        </p>
        <Alert>{change.error instanceof Error ? change.error.message : ""}</Alert>
      </div>
      <div className="row">
        {offer.online ? (
          <Link className="btn btn-primary btn-small" to={`/offres/${offer.id}`}>
            {t("Postuler")}
          </Link>
        ) : null}
        <button
          type="button"
          className="link-button"
          aria-label={t("Retirer {name}", { name: offer.title })}
          disabled={change.isPending}
          onClick={() => change.mutate(false)}
        >
          {t("Retirer")}
        </button>
      </div>
    </div>
  );
}

/** Offers of the companies kept for later. An application takes them out of this list. */
export function SavedOffers() {
  const { data, error } = useSavedOffers();
  if (error) return <Alert>{error instanceof Error ? error.message : ""}</Alert>;
  if (!data?.offers.length) return null;
  return (
    <Card title={t("Offres enregistrées ({count})", { count: data.offers.length })}>
      <div className="app-list">
        {data.offers.map((offer) => (
          <SavedRow key={offer.id} offer={offer} />
        ))}
      </div>
    </Card>
  );
}
