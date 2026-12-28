import type { SentOffers } from "../api/school";
import { t } from "../i18n";
import { useState } from "react";
import { ElsewhereCard } from "./ElsewhereCard";
import { BrowsedCard } from "./OfferSearch";

const SHOWN = 3;

/** What the school of the student sent: the offers that fit their search come first. */
export function SchoolSent({ name, offers }: SentOffers) {
  const [all, setAll] = useState(false);
  return (
    <>
      <h2>{t("{school} vous envoie des offres", { school: name })}</h2>
      <div className="jobs">
        {(all ? offers : offers.slice(0, SHOWN)).map((offer) =>
          "url" in offer ? <ElsewhereCard key={offer.url} offer={offer} /> : <BrowsedCard key={offer.id} offer={offer} />,
        )}
      </div>
      {!all && offers.length > SHOWN ? (
        <div>
          <button type="button" className="link-button" onClick={() => setAll(true)}>
            {t("Voir les {count} offres de mon école", { count: offers.length })}
          </button>
        </div>
      ) : null}
    </>
  );
}
