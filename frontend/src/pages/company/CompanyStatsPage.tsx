import { useState } from "react";
import { Link } from "react-router-dom";
import { offerStatus, useCompanyHome, type CompanyOffer } from "../../api/company";
import { Empty } from "../../components/Empty";
import { Stats, viewRate } from "../../components/Stats";
import { Alert, Button, Card, Loading, Select } from "../../components/ui";
import { msg, t } from "../../i18n";
import { StatusNotice } from "./CompanyHomePage";

const RANKINGS = { applications: msg("Candidatures"), views: msg("Vues"), hired: msg("Recrutements") };
type Ranking = keyof typeof RANKINGS;
const SHOWN = 5;

const count = (offer: CompanyOffer, figure: Ranking) => offer[figure] ?? 0;

/** Best first. Equal offers are told apart by the other figures. */
const ranked = (offers: CompanyOffer[], by: Ranking) =>
  [...offers].sort((a, b) =>
    [by, "hired" as const, "applications" as const, "views" as const].reduce((order, figure) => order || count(b, figure) - count(a, figure), 0),
  );

function RankedOffer({ offer, by, best }: { offer: CompanyOffer; by: Ranking; best: number }) {
  const figure = (name: Ranking, text: string) => (name === by ? <strong>{text}</strong> : <span className="muted">{text}</span>);
  return (
    <li>
      <h3>
        <Link to={`/offres/${offer.id}`}>{offer.title}</Link>
        {offer.status === "published" && !offer.expired ? null : <span className="tag tag-warn">{t(offerStatus(offer))}</span>}
      </h3>
      <div className="rank-track" aria-hidden="true">
        <div className="rank-bar" style={{ width: `${best ? (count(offer, by) / best) * 100 : 0}%` }} />
      </div>
      <p className="rank-figures">
        {figure("views", t("Vues : {count}", { count: count(offer, "views") }))}
        {figure("applications", t("Candidatures : {count}", { count: count(offer, "applications") }))}
        {figure("hired", t("Recrutements : {count}", { count: count(offer, "hired") }))}
      </p>
    </li>
  );
}

/** All the offers of the company together, then one by one from the best. */
export function CompanyStatsPage() {
  const { data, isLoading, error } = useCompanyHome();
  const [by, setBy] = useState<Ranking>("applications");
  const [all, setAll] = useState(false);
  if (isLoading) return <Loading />;
  if (error || !data) return <Alert>{error instanceof Error ? error.message : t("Chargement impossible.")}</Alert>;
  // A draft was never shown to anyone.
  const offers = ranked(data.offers.filter((offer) => offer.published_at), by);
  const total = (figure: Ranking) => offers.reduce((sum, offer) => sum + count(offer, figure), 0);
  return (
    <div className="page">
      <h1>{t("Statistiques")}</h1>
      <StatusNotice status={data.company.status} />
      {offers.length === 0 ? (
        <Card>
          <Empty picture="offers" title={t("Aucun chiffre pour le moment.")}>
            <p className="muted">{t("Publiez une offre : ses vues et ses candidatures seront comptées ici.")}</p>
          </Empty>
        </Card>
      ) : (
        <>
          <Stats
            items={[
              { icon: "eye", value: total("views"), label: t("vues de vos offres") },
              { icon: "user", value: total("applications"), label: t("candidatures reçues") },
              viewRate(total("applications"), total("views")),
              { icon: "check", value: total("hired"), label: t("recrutements") },
            ]}
          />
          <Card
            title={t("Vos offres qui marchent le mieux")}
            voice="best-offers"
            actions={
              <label className="rank-by">
                <span className="muted">{t("Classer par")}</span>
                <Select value={by} onChange={(e) => setBy(e.target.value as Ranking)}>
                  {Object.entries(RANKINGS).map(([value, label]) => (
                    <option key={value} value={value}>
                      {t(label)}
                    </option>
                  ))}
                </Select>
              </label>
            }
          >
            <ol className="ranking">
              {(all ? offers : offers.slice(0, SHOWN)).map((offer) => (
                <RankedOffer key={offer.id} offer={offer} by={by} best={count(offers[0], by)} />
              ))}
            </ol>
            {!all && offers.length > SHOWN ? (
              <Button variant="secondary" onClick={() => setAll(true)}>
                {t("Voir toutes les offres ({count})", { count: offers.length })}
              </Button>
            ) : null}
            <p className="muted small">
              {t("Une candidature retirée, ou effacée après deux ans, n'est plus comptée. Une offre supprimée non plus.")}
            </p>
          </Card>
        </>
      )}
    </div>
  );
}
