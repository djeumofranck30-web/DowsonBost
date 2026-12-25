import type { ReactNode } from "react";
import { languageLevel, periodText, SKILL_LEVELS, type Background } from "../api/background";
import { LANGUAGE_NAMES } from "../api/company";
import { t } from "../i18n";

const join = (parts: string[]) => parts.filter(Boolean).join(" · ");
const isWeb = (url: string) => /^https?:\/\//i.test(url);

function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div>
      <h3>{title}</h3>
      {children}
    </div>
  );
}

function Entry({ title, text, url = "" }: { title: string; text?: string; url?: string }) {
  return (
    <div className="entry-view">
      {title ? <strong>{title}</strong> : null}
      {isWeb(url) ? (
        <>
          {" "}
          <a href={url} target="_blank" rel="noopener noreferrer">
            {t("Voir")}
          </a>
        </>
      ) : null}
      {text ? <p className="pre small">{text}</p> : null}
    </div>
  );
}

/** Profile of a candidate as a company reads it: only the parts that are filled in. */
export function BackgroundView({ value }: { value: Background }) {
  const { experiences, education, skills, languages, certifications, driving_licences, projects, volunteering } = value;
  const links = Object.entries(value.links ?? {}).filter(([, url]) => isWeb(url));
  const names: Record<string, string> = { linkedin: "LinkedIn", github: "GitHub", portfolio: "Portfolio" };
  return (
    <>
      {value.headline || value.summary ? (
        <Part title={value.headline || t("Présentation")}>{value.summary ? <p className="pre small">{value.summary}</p> : null}</Part>
      ) : null}
      {links.length ? (
        <p className="row">
          {links.map(([name, url]) => (
            <a key={name} href={url} target="_blank" rel="noopener noreferrer">
              {names[name]}
            </a>
          ))}
        </p>
      ) : null}
      {experiences.length ? (
        <Part title={t("Expériences")}>
          {experiences.map((e, i) => (
            <Entry key={i} title={join([e.title, e.company, e.city, periodText(e)])} text={e.description} />
          ))}
        </Part>
      ) : null}
      {education.length ? (
        <Part title={t("Formation")}>
          {education.map((e, i) => (
            <Entry key={i} title={join([e.degree, e.school, periodText(e)])} text={e.description} />
          ))}
        </Part>
      ) : null}
      {skills.length ? (
        <Part title={t("Compétences")}>
          <p className="small">{skills.map((s) => (s.level ? `${s.name} (${t(SKILL_LEVELS[s.level])})` : s.name)).join(", ")}</p>
        </Part>
      ) : null}
      {languages.length ? (
        <Part title={t("Langues")}>
          <p className="small">
            {languages.map((l) => [t(LANGUAGE_NAMES[l.name] ?? l.name), l.level ? `(${languageLevel(l.level)})` : ""].filter(Boolean).join(" ")).join(", ")}
          </p>
        </Part>
      ) : null}
      {certifications.length || driving_licences.length ? (
        <Part title={t("Certifications et permis")}>
          <p className="small">
            {[...certifications.map((c) => join([c.name, c.issuer, c.year])), ...driving_licences.map((name) => t("Permis {name}", { name }))].join(", ")}
          </p>
        </Part>
      ) : null}
      {projects.length || volunteering.length ? (
        <Part title={t("Projets et bénévolat")}>
          {projects.map((p, i) => (
            <Entry key={i} title={p.name} text={p.description} url={p.url} />
          ))}
          {volunteering.map((v, i) => (
            <Entry key={`v${i}`} title={join([v.role, v.organisation])} text={v.description} />
          ))}
        </Part>
      ) : null}
      {value.interests ? (
        <Part title={t("Centres d'intérêt")}>
          <p className="pre small">{value.interests}</p>
        </Part>
      ) : null}
    </>
  );
}

/** Whether opening the profile would show more than the card does. */
export const hasBackground = (value: Background): boolean =>
  Boolean(value.headline || value.summary || value.interests) ||
  [value.experiences, value.education, value.languages, value.certifications, value.driving_licences, value.projects, value.volunteering].some((list) => list.length > 0);
