import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import companyPoster from "../assets/guide-entreprise.jpg";
import companyFilm from "../assets/guide-entreprise.mp4";
import companySubtitles from "../assets/guide-entreprise.vtt?no-inline";
import candidatePoster from "../assets/guide-candidat.jpg";
import candidateFilm from "../assets/guide-candidat.mp4";
import candidateSubtitles from "../assets/guide-candidat.vtt?no-inline";
import { get } from "../api/client";
import { Hero } from "../components/Hero";
import { LanguageSelect } from "../components/LanguageSelect";
import { Logo } from "../components/Logo";
import { ScoreBadge } from "../components/Score";
import { ThemeButton } from "../components/ThemeButton";
import { getLanguage, msg, t } from "../i18n";
import { scoreTone } from "../lib/format";

const STEPS = [
  { title: msg("Importez votre CV"), text: msg("En PDF ou en Word. DowsonBost y lit votre métier, votre expérience et vos compétences.") },
  { title: msg("Voyez vos offres classées"), text: msg("L'IA compare chaque offre à votre profil. Les plus proches arrivent en premier.") },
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

/** An offer as the results show it. The company is invented, and the page says so. */
function ExampleOffer() {
  const parts: Array<[string, number]> = [
    [t("Compétences"), 95],
    [t("Expérience"), 88],
    [t("Localisation"), 60],
  ];
  return (
    <article className="card" data-voice="score">
      <div className="job-head">
        <ScoreBadge score={91} />
        <div className="job-main">
          <h3>{t("Développeur Python")}</h3>
          <p className="muted">Atelier Nova · Lyon · {t("CDI")}</p>
        </div>
      </div>
      <div>
        {parts.map(([label, value]) => (
          <div className="subscore" key={label}>
            <span>{label}</span>
            <div className="meter">
              <div className={`meter-fill score-${scoreTone(value)}`} style={{ width: `${value}%` }} />
            </div>
            <span className="subscore-value">{value}</span>
          </div>
        ))}
      </div>
      <p>{t("Votre expérience couvre l'essentiel du poste. Docker est demandé et n'apparaît pas dans votre CV.")}</p>
      <p className="muted small">{t("Exemple avec une entreprise inventée.")}</p>
    </article>
  );
}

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
        <Hero title={t("Le bon poste, sans éplucher cent annonces")} text={t("DowsonBost lit votre CV, trouve les offres qui vous correspondent et les classe pour vous.")}>
          <div className="row" data-voice="start">
            <Link className="btn btn-primary" to="/inscription">
              {t("Créer un compte")}
            </Link>
            <Link className="btn btn-secondary" to="/inscription-entreprise">
              {t("Je recrute")}
            </Link>
          </div>
        </Hero>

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
            <ExampleOffer />
          </div>
        </section>

        <Films />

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
      </footer>
    </div>
  );
}
