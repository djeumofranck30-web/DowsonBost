import { useEffect, useRef, useState } from "react";
import { t } from "../i18n";
import { scoreTone } from "../lib/format";
import { prefersStill, useSlidingList } from "../lib/motion";
import { useSeen } from "../lib/useSeen";
import { Collapse } from "./Collapse";
import { ScoreBadge } from "./Score";

/** When each part starts, in milliseconds: the CV is read, the offers are scored, sorted, and the best one opens. */
const PARTS = [0, 1900, 3500, 4700];
const LAST = PARTS.length;

/** What the site does with a CV, played once when a visitor gets there. The company is invented, and the page says so. */
export function LiveDemo() {
  const box = useRef<HTMLElement>(null);
  const seen = useSeen(box);
  const still = prefersStill() || !("IntersectionObserver" in window);
  const [part, setPart] = useState(still ? LAST : 0);
  const [round, setRound] = useState(0);
  const list = useSlidingList<HTMLOListElement>();

  useEffect(() => {
    if (still) return setPart(LAST);
    if (!seen) return;
    const timers = PARTS.map((at, index) => window.setTimeout(() => setPart(index + 1), at));
    return () => timers.forEach(clearTimeout);
  }, [still, seen, round]);

  const offers = [
    { id: "tester", title: t("Testeur logiciel"), score: 58 },
    { id: "web", title: t("Développeur web"), score: 76 },
    { id: "python", title: t("Développeur Python"), score: 91 },
  ];
  const shown = part >= 3 ? [...offers].sort((a, b) => b.score - a.score) : offers;
  const said = part < 2 ? t("DowsonBost lit le CV…") : part < 3 ? t("Il compare chaque offre au profil…") : t("Les offres sont classées, la meilleure en premier.");
  const parts: Array<[string, number]> = [
    [t("Compétences"), 95],
    [t("Expérience"), 88],
    [t("Localisation"), 60],
  ];

  return (
    <article className="card demo" data-voice="score" data-part={part} ref={box}>
      <div className="demo-cv">
        <span className="working-cv" aria-hidden="true">
          <i />
          <i />
          <i />
          <i />
          {part === 1 ? <b /> : null}
        </span>
        <p>
          <strong key={said}>{said}</strong>
          <span className="muted small">{t("Exemple avec une entreprise inventée.")}</span>
        </p>
      </div>
      <ol className="demo-list" ref={list}>
        {shown.map(({ id, title, score }) => (
          <li key={id} data-key={id}>
            <ScoreBadge score={score} pending={part < 2} />
            <div>
              <h3>{title}</h3>
              <p className="muted">Atelier Nova · Lyon · {t("CDI")}</p>
            </div>
          </li>
        ))}
      </ol>
      <Collapse open={part >= LAST}>
        <div className="demo-why">
          {parts.map(([label, value]) => (
            <div className="subscore" key={label}>
              <span>{label}</span>
              <div className="meter">
                <div className={`meter-fill score-${scoreTone(value)}`} style={{ width: `${value}%` }} />
              </div>
              <span className="subscore-value">{value}</span>
            </div>
          ))}
          <p>{t("Votre expérience couvre l'essentiel du poste. Docker est demandé et n'apparaît pas dans votre CV.")}</p>
        </div>
      </Collapse>
      {still ? null : (
        <button
          type="button"
          className="link-button"
          disabled={part < LAST}
          onClick={() => {
            setPart(0);
            setRound(round + 1);
          }}
        >
          {t("Revoir la démonstration")}
        </button>
      )}
    </article>
  );
}
