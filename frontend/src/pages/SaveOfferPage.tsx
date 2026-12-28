import { useState, type FormEvent } from "react";
import { Link, useLocation } from "react-router-dom";
import { useTrackOffer } from "../components/ElsewhereCard";
import { Icon } from "../components/Icon";
import { Alert, Button, Card, Field, TextArea, TextInput } from "../components/ui";
import { t } from "../i18n";
import { offerInAddress } from "../lib/extension";
import { isoDay } from "../lib/trial";

/** Opened by the extension, by the bookmark, or by the « Share » menu of a phone. The person checks, then keeps. */
export function SaveOfferPage() {
  const { search, hash } = useLocation();
  // Another offer sent to the tab already open starts again.
  return <SaveOffer key={search + hash} search={search} hash={hash} />;
}

function SaveOffer({ search, hash }: { search: string; hash: string }) {
  const [offer, setOffer] = useState(() => offerInAddress(search, hash));
  const [read] = useState(Boolean(offer.title));
  const track = useTrackOffer();
  const set = (name: keyof typeof offer) => (event: { target: { value: string } }) => setOffer({ ...offer, [name]: event.target.value });

  function save(status: "saved" | "applied") {
    const link = offer.url.trim();
    const url = link && !/^https?:\/\//i.test(link) ? `https://${link}` : link;
    let source = "";
    try {
      source = new URL(url).hostname.replace(/^www\./, "").slice(0, 80);
    } catch {
      /* no address */
    }
    track.mutate({ ...offer, title: offer.title.trim(), url, source, status, ...(status === "applied" ? { applied_on: isoDay(new Date()) } : {}) });
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const { value } = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement;
    save(value === "applied" ? "applied" : "saved");
  }

  if (track.data) {
    return (
      <div className="page">
        <section className="card save-done" role="status">
          <span className="save-tick">
            <Icon name="check" size={44} />
          </span>
          <h1>{track.data.status === "saved" ? t("Offre enregistrée") : t("Candidature ajoutée")}</h1>
          <p>{[offer.title, offer.company].filter(Boolean).join(" · ")}</p>
          <div className="row">
            <Link className="btn btn-primary" to="/candidatures">
              {track.data.status === "saved" ? t("Préparer ma candidature") : t("Voir mes candidatures")}
            </Link>
            <Link className="btn btn-secondary" to={`/simulation?candidature=${track.data.result_id}`}>
              {t("M'entraîner à l'entretien")}
            </Link>
          </div>
          <p className="muted small">{t("Vous pouvez aussi fermer cet onglet et continuer vos recherches.")}</p>
        </section>
      </div>
    );
  }

  return (
    <div className="page">
      <h1>{t("Enregistrer une offre vue ailleurs")}</h1>
      <p className="muted">
        {read ? t("Voici ce que nous avons lu sur la page. Vérifiez, puis gardez-la avec vos autres offres.") : t("Collez le lien de l'offre et donnez-lui un titre : elle rejoint vos autres offres.")}
      </p>
      <Card>
        <form className="stack" onSubmit={submit}>
          <Field label={t("Titre de l'offre")}>
            <TextInput required maxLength={200} value={offer.title} onChange={set("title")} />
          </Field>
          <div className="grid-2">
            <Field label={t("Entreprise")}>
              <TextInput maxLength={160} value={offer.company} onChange={set("company")} />
            </Field>
            <Field label={t("Ville")}>
              <TextInput maxLength={160} value={offer.location} onChange={set("location")} />
            </Field>
          </div>
          <Field label={t("Lien de l'offre")}>
            <TextInput inputMode="url" maxLength={2000} placeholder={"https://"} value={offer.url} onChange={set("url")} />
          </Field>
          <Field label={t("Texte de l'offre (facultatif)")} hint={t("Avec le texte, votre lettre et votre entretien sont préparés pour cette offre précise.")}>
            <TextArea rows={offer.description ? 8 : 3} maxLength={20000} value={offer.description} onChange={set("description")} />
          </Field>
          <Alert>{track.error instanceof Error ? track.error.message : ""}</Alert>
          <div className="row">
            <Button type="submit" value="saved" busy={track.isPending}>
              <Icon name="bookmark" size={18} /> {t("Garder cette offre")}
            </Button>
            <Button type="submit" value="applied" variant="secondary" busy={track.isPending}>
              {t("J'ai déjà postulé")}
            </Button>
          </div>
        </form>
      </Card>
      {read ? null : (
        <p>
          <Link to="/extension">{t("Enregistrer en un clic depuis n'importe quel site")}</Link>
        </p>
      )}
    </div>
  );
}
