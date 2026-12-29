import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import companyPoster from "../assets/guide-entreprise.jpg";
import companyFilm from "../assets/guide-entreprise.mp4";
import companySubtitles from "../assets/guide-entreprise.vtt?no-inline";
import candidatePoster from "../assets/guide-candidat.jpg";
import candidateFilm from "../assets/guide-candidat.mp4";
import candidateSubtitles from "../assets/guide-candidat.vtt?no-inline";
import { get } from "../api/client";
import type { SiteReviews } from "../api/siteReviews";
import type { BrowsedOffer, OfferPageOf } from "../api/company";
import { cleanPlaces, PlacesInput } from "../components/CityField";
import { ContractChips } from "../components/SearchFields";
import { Hero } from "../components/Hero";
import { LanguageSelect } from "../components/LanguageSelect";
import { LiveDemo } from "../components/LiveDemo";
import { Logo } from "../components/Logo";
import { MotionButton } from "../components/MotionButton";
import { SiteReviewList } from "../components/SiteReview";
import { formatNote, Stars } from "../components/Stars";
import { BrowsedCard } from "../components/OfferSearch";
import { ThemeButton } from "../components/ThemeButton";
import { Button, Field, TextInput } from "../components/ui";
import { getLanguage, msg, t } from "../i18n";

const STEPS = [
  { title: msg("Importez votre CV"), text: msg("En PDF ou en Word. DowsonBost y lit votre métier, votre expérience et vos compétences.") },
  { title: msg("Voyez vos offres classées"), text: msg("DowsonBost compare chaque offre à votre profil, avec l'aide de l'IA. Les plus proches arrivent en premier.") },
  {
    title: msg("Postulez, puis suivez tout"),
    text: msg("Lettre et CV adaptés à l'offre, questions d'entretien probables, relances : vos candidatures avancent au même endroit."),
  },
];

const FILMS = {
  candidate: { label: msg("Je cherche un emploi"), file: candidateFilm, poster: candidatePoster, subtitles: candidateSubtitles },
  company: { label: msg("Je recrute"), file: companyFilm, poster: companyPoster, subtitles: companySubtitles },
};

const HIRING = [
  { title: msg("Déposez vos offres"), text: msg("Vous fixez les compétences, l'expérience et le score minimum. L'offre s'affiche chez les candidats qui correspondent.") },
  { title: msg("Trouvez des candidats"), text: msg("Cherchez parmi ceux qui ont accepté d'être visibles, puis invitez-les à postuler.") },
  { title: msg("Échangez sur place"), text: msg("Lisez les candidatures et les CV, changez leur statut et écrivez aux candidats sans quitter DowsonBost.") },
];

const CONTROL = [
  { title: msg("Vous validez chaque envoi"), text: msg("Aucune candidature ne part sans votre accord. Vous relisez la lettre et le CV avant.") },
  { title: msg("Invisible par défaut"), text: msg("Les entreprises voient votre profil seulement si vous l'acceptez, et jamais vos coordonnées avant que vous postuliez.") },
  { title: msg("Vos données restent à vous"), text: msg("Téléchargez-les ou supprimez votre compte quand vous voulez, depuis votre profil.") },
];

function Films() {
  const [shown, setShown] = useState<keyof typeof FILMS>("candidate");
  const film = FILMS[shown];
  return (
    <section>
      <div className="welcome-wrap films" data-voice="film">
        <div className="films-head">
          <h2>{t("DowsonBost en une minute")}</h2>
          <div className="switch" role="group" aria-label={t("DowsonBost en une minute")}>
            {(Object.keys(FILMS) as Array<keyof typeof FILMS>).map((key) => (
              <button key={key} type="button" aria-pressed={shown === key} onClick={() => setShown(key)}>
                {t(FILMS[key].label)}
              </button>
            ))}
          </div>
        </div>
        {/* Nothing but the picture is loaded before a click on play. */}
        <video key={shown} className="film" controls playsInline preload="none" poster={film.poster} src={film.file} aria-label={t(film.label)}>
          <track kind="captions" srcLang="fr" label="Français" src={film.subtitles} />
        </video>
        {getLanguage() === "fr" ? null : <p className="muted small">{t("Vidéo en français.")}</p>}
      </div>
    </section>
  );
}

interface Testimonial {
  body: string;
  job: string;
  locale: string;
  organisation: string;
  city: string;
  name: string;
  kind: "candidate" | "company" | "school";
}

/** Written by real accounts, who agreed, and read by the administrator. Nothing is shown without any. */
function Testimonials() {
  const { data } = useQuery({ queryKey: ["testimonials"], queryFn: () => get<{ testimonials: Testimonial[] }>("/testimonials").then((answer) => answer.testimonials), staleTime: 300_000, retry: false });
  if (!data?.length) return null;
  return (
    <section>
      <div className="welcome-wrap testimonials">
        <h2>{t("Ce qu'ils en disent")}</h2>
        <ul>
          {data.map((one, index) => (
            <li className="card" key={index}>
              <blockquote lang={one.locale}>{one.body}</blockquote>
              <p>
                <strong>{one.name}</strong>
                <span className="muted small">{[one.job, one.organisation, one.city].filter(Boolean).join(" · ")}</span>
              </p>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

const REVIEWS_SHOWN = 3;

/** Nothing until an administrator puts the reviews online. */
function Reviews() {
  const { data } = useQuery({ queryKey: ["site-reviews"], queryFn: () => get<SiteReviews>("/site-reviews"), staleTime: 300_000, retry: false });
  if (!data?.count) return null;
  return (
    <section>
      <div className="welcome-wrap site-reviews">
        <h2>{t("Les avis sur DowsonBost")}</h2>
        <div className="reviews-top">
          <div className="reviews-average">
            <strong>{formatNote(data.average ?? 0)}</strong>
            <Stars value={data.average ?? 0} size={24} />
            <span className="muted small">{t("Nombre d'avis : {count}", { count: data.count })}</span>
          </div>
          {data.reviews.length ? <SiteReviewList reviews={data.reviews.slice(0, REVIEWS_SHOWN)} /> : null}
        </div>
        <p className="muted small">
          {t("Avis de comptes qui ont utilisé le site, relus avant publication, du plus récent au plus ancien.")}{" "}
          <Link to="/avis">{t("Lire tous les avis et comment ils sont traités")}</Link>
        </p>
      </div>
    </section>
  );
}

/** The first useful thing: offers, before any account. */
function SearchForm() {
  const navigate = useNavigate();
  const [title, setTitle] = useState("");
  const [place, setPlace] = useState("");
  const [contracts, setContracts] = useState<string[]>([]);
  function submit(event: FormEvent) {
    event.preventDefault();
    const asked = Object.entries({ title: title.trim(), place: cleanPlaces(place) }).filter(([, text]) => text);
    navigate(`/emplois?${new URLSearchParams([...asked, ...contracts.map((contract) => ["contract", contract])])}`);
  }
  return (
    <form role="search" className="hero-search" onSubmit={submit}>
      <Field label={t("Métier")}>
        <TextInput type="search" maxLength={160} placeholder={t("ex. Vendeur")} value={title} onChange={(event) => setTitle(event.target.value)} />
      </Field>
      <PlacesInput value={place} onChange={setPlace} />
      <ContractChips any label={t("Type de contrat")} value={contracts} onChange={setContracts} />
      <Button type="submit">{t("Voir les offres")}</Button>
    </form>
  );
}

const NEWEST = 3;

/** The last offers of the companies. Nothing is shown without any. */
function NewestOffers() {
  const { data } = useQuery({ queryKey: ["newest-offers"], queryFn: () => get<OfferPageOf>("/public-offers"), staleTime: 300_000, retry: false });
  const offers = (data?.offers ?? []).filter((offer): offer is BrowsedOffer => !("url" in offer)).slice(0, NEWEST);
  if (!offers.length) return null;
  return (
    <section>
      <div className="welcome-wrap newest">
        <h2>{t("Les dernières offres")}</h2>
        <div className="jobs">
          {offers.map((offer) => (
            <BrowsedCard key={offer.id} offer={offer} />
          ))}
        </div>
        <Link to="/emplois">{t("Voir toutes les offres")}</Link>
      </div>
    </section>
  );
}

/** What a visitor sees at the address of the site, before signing in. */
export function HomePage() {
  return (
    <div className="welcome">
      <header className="welcome-wrap welcome-bar">
        <Logo />
        <LanguageSelect />
        <ThemeButton />
        <Link className="btn btn-secondary" to="/connexion">
          {t("Se connecter")}
        </Link>
      </header>
      <main id="main" tabIndex={-1}>
        <Hero title={t("Le bon poste, sans éplucher cent annonces")} text={t("Cherchez tout de suite, sans compte. Avec votre CV, DowsonBost classe ensuite les offres pour vous.")}>
          <SearchForm />
          <div className="row" data-voice="start">
            <Link className="btn btn-secondary" to="/inscription">
              {t("Créer un compte")}
            </Link>
            <Link className="btn btn-secondary" to="/inscription-entreprise">
              {t("Je recrute")}
            </Link>
          </div>
        </Hero>

        <NewestOffers />

        <section className="climb">
          <div className="welcome-wrap climb-stairs" data-voice="steps">
            <div className="climb-title">
              <h2>{t("Trois marches entre votre CV et l'entretien")}</h2>
            </div>
            {STEPS.map(({ title, text }, index) => (
              <div className="climb-step" key={title} style={{ "--rank": index + 1 } as React.CSSProperties}>
                <h3>{t(title)}</h3>
                <p>{t(text)}</p>
              </div>
            ))}
          </div>
        </section>

        <section className="proof">
          <div className="welcome-wrap">
            <div className="proof-text">
              <h2>{t("Un score, et ses raisons")}</h2>
              <p>
                {t("Chaque offre reçoit une note sur 100, avec ce qui colle à votre profil et ce qui manque. Vous savez en un coup d'œil où mettre votre énergie.")}
              </p>
            </div>
            <LiveDemo />
          </div>
        </section>

        <Films />

        <Reviews />

        <Testimonials />

        <section className="hiring">
          <div className="welcome-wrap" data-voice="hiring">
            <div className="hiring-text">
              <h2>{t("Vous recrutez ? Parlez aux bons profils")}</h2>
              <p>{t("Chaque entreprise est vérifiée avant que ses offres soient visibles.")}</p>
              <Link className="btn btn-sun" to="/inscription-entreprise">
                {t("Créer un compte entreprise")}
              </Link>
            </div>
            <ul>
              {HIRING.map(({ title, text }) => (
                <li key={title}>
                  <h3>{t(title)}</h3>
                  <p>{t(text)}</p>
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section>
          <div className="welcome-wrap control" data-voice="control">
            <h2>{t("Vous gardez la main")}</h2>
            <dl>
              {CONTROL.map(({ title, text }) => (
                <div key={title}>
                  <dt>{t(title)}</dt>
                  <dd>{t(text)}</dd>
                </div>
              ))}
            </dl>
          </div>
        </section>
      </main>
      <footer className="welcome-wrap welcome-foot">
        <Logo />
        <ThemeButton />
        <Link to="/inscription-ecole">{t("École ou CFA")}</Link>
        <Link to="/confidentialite">{t("Vos données")}</Link>
        <Link to="/conditions">{t("Conditions d'utilisation")}</Link>
        <Link to="/regles">{t("Règles de publication")}</Link>
        <Link to="/mentions-legales">{t("Mentions légales")}</Link>
        <MotionButton />
      </footer>
    </div>
  );
}
