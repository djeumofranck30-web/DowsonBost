import { msg, t } from "../i18n";
import { Icon, type IconName } from "./Icon";

/** What a company may arrange, by the code of the server (services/accessibility.py). */
export const ACCOMMODATIONS: Record<string, { icon: IconName; label: string }> = {
  premises: { icon: "access", label: msg("Locaux accessibles en fauteuil roulant") },
  workstation: { icon: "wrench", label: msg("Poste de travail aménagé") },
  hours: { icon: "clock", label: msg("Horaires aménagés") },
  remote: { icon: "home", label: msg("Télétravail possible") },
  interview: { icon: "people", label: msg("Entretien adapté (temps, visio, interprète)") },
  communication: { icon: "chat", label: msg("Consignes écrites, langue des signes ou lecteur d'écran") },
  contact: { icon: "user", label: msg("Une personne référente handicap") },
};

/** On the card of an offer. */
export function WelcomeTag() {
  return (
    <span className="tag tag-flat open-to-all">
      <Icon name="access" size={16} />
      {t("Accueille les personnes handicapées")}
    </span>
  );
}

/** What the company arranges, on the whole offer. Nothing when it did not say. */
export function Accommodations({ names }: { names?: string[] }) {
  const known = (names ?? []).filter((name) => name in ACCOMMODATIONS);
  if (!known.length) return null;
  return (
    <ul className="accommodations">
      {known.map((name) => (
        <li key={name}>
          <Icon name={ACCOMMODATIONS[name].icon} />
          {t(ACCOMMODATIONS[name].label)}
        </li>
      ))}
    </ul>
  );
}

/** In the form of the company. */
export function AccommodationChoice({ value, onChange }: { value: string[]; onChange: (value: string[]) => void }) {
  return (
    <div className="stack">
      <p className="muted">
        {t("Tous les postes sont ouverts aux personnes handicapées. Dites ce que vous pouvez aménager : votre offre apparaît alors dans le filtre qu'elles utilisent.")}
      </p>
      <div className="chips">
        {Object.entries(ACCOMMODATIONS).map(([name, { icon, label }]) => {
          const on = value.includes(name);
          return (
            <button
              type="button"
              key={name}
              className={`chip chip-icon ${on ? "chip-on" : ""}`}
              aria-pressed={on}
              onClick={() => onChange(on ? value.filter((other) => other !== name) : [...value, name])}
            >
              <Icon name={icon} size={18} />
              {t(label)}
            </button>
          );
        })}
      </div>
    </div>
  );
}
