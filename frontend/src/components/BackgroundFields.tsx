import { useRef, useState, type ReactNode } from "react";
import {
  availabilityText,
  DRIVING_LICENCES,
  LANGUAGE_LEVELS,
  languageLevel,
  NO_LINKS,
  periodText,
  SKILL_LEVELS,
  type Background,
  type Hideable,
  type Levelled,
  type Period,
} from "../api/background";
import { DIPLOMAS, LANGUAGE_NAMES } from "../api/company";
import { getLanguage, t } from "../i18n";
import { Button, Checkbox, Field, FoldCard, Select, TextArea, TextInput } from "./ui";

interface Props {
  value: Background;
  onChange: (change: Partial<Background>) => void;
}

const line = (parts: Array<string | undefined>) => parts.filter(Boolean).join(" · ");

/** Entries folded under their title. A new one opens so that it can be filled in. */
function Entries<T extends object>({
  items,
  blank,
  title,
  addLabel,
  onChange,
  children,
}: {
  items: T[];
  blank: T;
  title: (item: T) => string;
  addLabel: string;
  onChange: (items: T[]) => void;
  children: (item: T, set: (change: Partial<T>) => void) => ReactNode;
}) {
  const [added, setAdded] = useState<number | null>(null);
  // An entry keeps its key when another one is removed: what is being typed stays in its place.
  const keys = useRef<number[]>([]);
  while (keys.current.length < items.length) keys.current.push((keys.current.at(-1) ?? 0) + 1);
  return (
    <div className="stack">
      {items.map((item, index) => (
        <details className="entry" key={keys.current[index]} open={index === added || undefined}>
          <summary>{title(item) || t("À compléter")}</summary>
          <div className="stack">
            {children(item, (change) => onChange(items.map((other, i) => (i === index ? { ...other, ...change } : other))))}
            <div>
              <button
                type="button"
                className="link-button"
                onClick={() => {
                  setAdded(null);
                  keys.current.splice(index, 1);
                  onChange(items.filter((_, i) => i !== index));
                }}
              >
                {t("Supprimer")}
              </button>
            </div>
          </div>
        </details>
      ))}
      <div>
        <Button
          type="button"
          variant="secondary"
          onClick={() => {
            setAdded(items.length);
            onChange([...items, blank]);
          }}
        >
          {addLabel}
        </Button>
      </div>
    </div>
  );
}

function MonthField({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) {
  const [year, setYear] = useState(value.slice(0, 4));
  const month = value.slice(5);
  const give = (nextYear: string, nextMonth: string) =>
    onChange(/^(19|20)\d\d$/.test(nextYear) ? [nextYear, nextMonth].filter(Boolean).join("-") : "");
  return (
    <Field label={label} group>
      <span className="month">
        <Select aria-label={t("{label} : mois", { label })} value={month} disabled={!value} onChange={(e) => give(year, e.target.value)}>
          <option value="">{t("Mois")}</option>
          {Array.from({ length: 12 }, (_, index) => (
            <option key={index} value={String(index + 1).padStart(2, "0")}>
              {new Date(2024, index).toLocaleDateString(getLanguage(), { month: "long" })}
            </option>
          ))}
        </Select>
        <TextInput
          aria-label={t("{label} : année", { label })}
          inputMode="numeric"
          maxLength={4}
          placeholder={t("Année")}
          value={year}
          onChange={(e) => {
            setYear(e.target.value);
            give(e.target.value, month);
          }}
        />
      </span>
    </Field>
  );
}

function PeriodFields({ value, currentLabel, onChange }: { value: Period; currentLabel: string; onChange: (change: Partial<Period>) => void }) {
  return (
    <>
      <div className="grid-2">
        <MonthField label={t("Début")} value={value.start} onChange={(start) => onChange({ start })} />
        {value.current ? null : <MonthField label={t("Fin")} value={value.end} onChange={(end) => onChange({ end })} />}
      </div>
      <Checkbox
        label={currentLabel}
        checked={value.current}
        onChange={(e) => onChange({ current: e.target.checked, ...(e.target.checked ? { end: "" } : {}) })}
      />
    </>
  );
}

/** Names with a level, added by typing them separated by commas. */
function LevelledList({
  label,
  placeholder,
  items,
  levels,
  onChange,
}: {
  label: string;
  placeholder: string;
  items: Levelled[];
  levels: Array<[string, string]>;
  onChange: (items: Levelled[]) => void;
}) {
  const [typed, setTyped] = useState("");
  function add() {
    const known = new Set(items.map((item) => item.name.toLowerCase()));
    const names = typed.split(/[,;\n]/).map((name) => name.trim()).filter((name) => name && !known.has(name.toLowerCase()) && known.add(name.toLowerCase()));
    if (names.length) onChange([...items, ...names.map((name) => ({ name, level: "" }))]);
    setTyped("");
  }
  const shown = (name: string) => t(LANGUAGE_NAMES[name] ?? name);
  return (
    <Field label={label} group>
      {items.length ? (
        <ul className="levelled">
          {items.map((item) => (
            <li key={item.name}>
              <span>{shown(item.name)}</span>
              <Select
                aria-label={t("Niveau : {name}", { name: shown(item.name) })}
                value={item.level}
                onChange={(e) => onChange(items.map((other) => (other === item ? { ...item, level: e.target.value } : other)))}
              >
                <option value="">{t("Niveau")}</option>
                {levels.map(([level, text]) => (
                  <option key={level} value={level}>
                    {text}
                  </option>
                ))}
              </Select>
              <button
                type="button"
                className="link-button"
                aria-label={t("Retirer {name}", { name: shown(item.name) })}
                onClick={() => onChange(items.filter((other) => other !== item))}
              >
                {t("Retirer")}
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      <span className="adder">
        <TextInput
          aria-label={t("Ajouter : {label}", { label })}
          placeholder={placeholder}
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
          onBlur={add}
          onKeyDown={(e) => {
            if (e.key !== "Enter") return;
            e.preventDefault(); // adds instead of saving the page
            add();
          }}
        />
        <Button type="button" variant="secondary" onClick={add}>
          {t("Ajouter")}
        </Button>
      </span>
    </Field>
  );
}

/** Whether companies see these parts before an application. */
function ShownToCompanies({ parts, value, onChange }: Props & { parts: Hideable[] }) {
  const hidden = value.hidden ?? [];
  const others = hidden.filter((part) => !parts.includes(part));
  return (
    <Checkbox
      label={t("Montrer cette rubrique aux entreprises qui cherchent des candidats")}
      checked={!parts.some((part) => hidden.includes(part))}
      onChange={(e) => onChange({ hidden: e.target.checked ? others : [...others, ...parts] })}
    />
  );
}

/** Detailed profile. Nothing is required. */
export function BackgroundFields({ value, onChange }: Props) {
  const links = value.links ?? NO_LINKS;
  const extras = [...value.projects.map((p) => p.name), ...value.volunteering.map((v) => v.role)];
  return (
    <>
      <FoldCard id="presentation" title={t("Présentation")} summary={value.headline || t("Un titre et quelques lignes sur vous")}>
        <div className="stack">
          <Field label={t("Titre du profil")}>
            <TextInput
              maxLength={160}
              placeholder={t("ex. Développeuse Python, 5 ans d'expérience")}
              value={value.headline}
              onChange={(e) => onChange({ headline: e.target.value })}
            />
          </Field>
          <Field label={t("Quelques lignes sur vous")}>
            <TextArea rows={5} maxLength={2000} value={value.summary} onChange={(e) => onChange({ summary: e.target.value })} />
          </Field>
          <ShownToCompanies parts={["summary"]} value={value} onChange={onChange} />
        </div>
      </FoldCard>

      <FoldCard
        id="experiences"
        title={t("Expériences")}
        summary={line(value.experiences.map((e) => e.title)) || t("Emplois, stages, alternances, missions")}
      >
        <div className="stack">
          <Entries
            items={value.experiences}
            blank={{ title: "", company: "", city: "", start: "", end: "", current: false, description: "" }}
            title={(e) => line([e.title, e.company, periodText(e)])}
            addLabel={t("Ajouter une expérience")}
            onChange={(experiences) => onChange({ experiences })}
          >
            {(item, set) => (
              <>
                <div className="grid-2">
                  <Field label={t("Poste")}>
                    <TextInput maxLength={160} value={item.title} onChange={(e) => set({ title: e.target.value })} />
                  </Field>
                  <Field label={t("Entreprise")}>
                    <TextInput maxLength={160} value={item.company} onChange={(e) => set({ company: e.target.value })} />
                  </Field>
                  <Field label={t("Ville")}>
                    <TextInput maxLength={100} value={item.city} onChange={(e) => set({ city: e.target.value })} />
                  </Field>
                </div>
                <PeriodFields value={item} currentLabel={t("J'y travaille encore")} onChange={set} />
                <Field label={t("Missions et résultats")}>
                  <TextArea maxLength={2000} value={item.description} onChange={(e) => set({ description: e.target.value })} />
                </Field>
              </>
            )}
          </Entries>
          <ShownToCompanies parts={["experiences"]} value={value} onChange={onChange} />
          <Checkbox
            label={t("Montrer aussi le nom de mes employeurs")}
            checked={Boolean(value.show_employers)}
            disabled={value.hidden?.includes("experiences")}
            onChange={(e) => onChange({ show_employers: e.target.checked })}
          />
        </div>
      </FoldCard>

      <FoldCard id="education" title={t("Formation")} summary={line(value.education.map((e) => e.degree)) || t("Diplômes et études")}>
        <div className="stack">
          <Entries
            items={value.education}
            blank={{ degree: "", school: "", level: "", start: "", end: "", current: false, description: "" }}
            title={(e) => line([e.degree, e.school, periodText(e)])}
            addLabel={t("Ajouter une formation")}
            onChange={(education) => onChange({ education })}
          >
            {(item, set) => (
              <>
                <div className="grid-2">
                  <Field label={t("Diplôme")}>
                    <TextInput maxLength={200} value={item.degree} onChange={(e) => set({ degree: e.target.value })} />
                  </Field>
                  <Field label={t("École ou organisme")}>
                    <TextInput maxLength={160} value={item.school} onChange={(e) => set({ school: e.target.value })} />
                  </Field>
                  <Field label={t("Niveau")}>
                    <Select value={item.level} onChange={(e) => set({ level: e.target.value })}>
                      <option value="">{t("Choisir…")}</option>
                      {Object.entries(DIPLOMAS)
                        .filter(([level]) => level !== "none")
                        .map(([level, label]) => (
                          <option key={level} value={level}>
                            {t(label)}
                          </option>
                        ))}
                    </Select>
                  </Field>
                </div>
                <PeriodFields value={item} currentLabel={t("Études en cours")} onChange={set} />
              </>
            )}
          </Entries>
          <ShownToCompanies parts={["education"]} value={value} onChange={onChange} />
        </div>
      </FoldCard>

      <FoldCard
        id="skills"
        title={t("Compétences et langues")}
        summary={line([...value.skills.slice(0, 5).map((s) => s.name), ...value.languages.map((l) => t(LANGUAGE_NAMES[l.name] ?? l.name))]) || t("Ce que les entreprises cherchent en premier")}
      >
        <div className="stack">
          <LevelledList
            label={t("Compétences")}
            placeholder={t("ex. Python, SQL, Docker")}
            items={value.skills}
            levels={Object.entries(SKILL_LEVELS).map(([level, label]) => [level, t(label)])}
            onChange={(skills) => onChange({ skills })}
          />
          <LevelledList
            label={t("Langues")}
            placeholder={t("ex. Anglais, Espagnol")}
            items={value.languages}
            levels={LANGUAGE_LEVELS.map((level) => [level, languageLevel(level)])}
            onChange={(languages) => onChange({ languages })}
          />
        </div>
      </FoldCard>

      <FoldCard
        id="certifications"
        title={t("Certifications et permis")}
        summary={line([...value.certifications.map((c) => c.name), ...value.driving_licences.map((name) => t("Permis {name}", { name }))]) || t("CACES, habilitations, certificats, permis de conduire")}
      >
        <div className="stack">
          <Entries
            items={value.certifications}
            blank={{ name: "", issuer: "", year: "" }}
            title={(c) => line([c.name, c.issuer, c.year])}
            addLabel={t("Ajouter une certification")}
            onChange={(certifications) => onChange({ certifications })}
          >
            {(item, set) => (
              <div className="grid-2">
                <Field label={t("Certification")}>
                  <TextInput maxLength={160} value={item.name} onChange={(e) => set({ name: e.target.value })} />
                </Field>
                <Field label={t("Organisme")}>
                  <TextInput maxLength={120} value={item.issuer} onChange={(e) => set({ issuer: e.target.value })} />
                </Field>
                <Field label={t("Année")}>
                  <TextInput inputMode="numeric" maxLength={4} value={item.year} onChange={(e) => set({ year: e.target.value })} />
                </Field>
              </div>
            )}
          </Entries>
          <Field label={t("Permis de conduire")} group>
            <div className="chips">
              {DRIVING_LICENCES.map((name) => {
                const on = value.driving_licences.includes(name);
                return (
                  <button
                    key={name}
                    type="button"
                    className={`chip ${on ? "chip-on" : ""}`}
                    aria-pressed={on}
                    onClick={() => onChange({ driving_licences: on ? value.driving_licences.filter((other) => other !== name) : [...value.driving_licences, name] })}
                  >
                    {name}
                  </button>
                );
              })}
            </div>
          </Field>
          <ShownToCompanies parts={["certifications"]} value={value} onChange={onChange} />
        </div>
      </FoldCard>

      <FoldCard id="projects" title={t("Projets et bénévolat")} summary={line(extras) || t("Projets, associations, centres d'intérêt")}>
        <div className="stack">
          <Entries
            items={value.projects}
            blank={{ name: "", description: "", url: "" }}
            title={(p) => p.name}
            addLabel={t("Ajouter un projet")}
            onChange={(projects) => onChange({ projects })}
          >
            {(item, set) => (
              <>
                <div className="grid-2">
                  <Field label={t("Nom du projet")}>
                    <TextInput maxLength={160} value={item.name} onChange={(e) => set({ name: e.target.value })} />
                  </Field>
                  <Field label={t("Lien")}>
                    <TextInput maxLength={300} inputMode="url" value={item.url} onChange={(e) => set({ url: e.target.value })} />
                  </Field>
                </div>
                <Field label={t("Description")}>
                  <TextArea maxLength={1000} value={item.description} onChange={(e) => set({ description: e.target.value })} />
                </Field>
              </>
            )}
          </Entries>
          <Entries
            items={value.volunteering}
            blank={{ role: "", organisation: "", description: "" }}
            title={(v) => line([v.role, v.organisation])}
            addLabel={t("Ajouter du bénévolat")}
            onChange={(volunteering) => onChange({ volunteering })}
          >
            {(item, set) => (
              <>
                <div className="grid-2">
                  <Field label={t("Rôle")}>
                    <TextInput maxLength={160} value={item.role} onChange={(e) => set({ role: e.target.value })} />
                  </Field>
                  <Field label={t("Association")}>
                    <TextInput maxLength={160} value={item.organisation} onChange={(e) => set({ organisation: e.target.value })} />
                  </Field>
                </div>
                <Field label={t("Description")}>
                  <TextArea maxLength={600} value={item.description} onChange={(e) => set({ description: e.target.value })} />
                </Field>
              </>
            )}
          </Entries>
          <Field label={t("Centres d'intérêt")}>
            <TextArea rows={2} maxLength={600} value={value.interests} onChange={(e) => onChange({ interests: e.target.value })} />
          </Field>
          <ShownToCompanies parts={["projects", "volunteering", "interests"]} value={value} onChange={onChange} />
        </div>
      </FoldCard>

      <FoldCard
        id="availability"
        title={t("Disponibilité et liens")}
        summary={line([availabilityText(value.available_from), value.relocate ? t("Prêt à déménager") : ""]) || t("Quand vous pouvez commencer, LinkedIn, GitHub, portfolio")}
      >
        <div className="stack">
          <div className="grid-2">
            <Field label={t("Disponibilité")}>
              <Select
                value={value.available_from && value.available_from !== "now" ? "date" : value.available_from}
                onChange={(e) => onChange({ available_from: e.target.value === "date" ? new Date(Date.now() + 30 * 86400000).toISOString().slice(0, 10) : e.target.value })}
              >
                <option value="">{t("Non précisée")}</option>
                <option value="now">{t("Immédiate")}</option>
                <option value="date">{t("À partir d'une date")}</option>
              </Select>
            </Field>
            {value.available_from && value.available_from !== "now" ? (
              <Field label={t("Disponible à partir du")}>
                <TextInput type="date" required value={value.available_from} onChange={(e) => e.target.value && onChange({ available_from: e.target.value })} />
              </Field>
            ) : null}
          </div>
          <Checkbox label={t("Prêt à déménager pour un poste")} checked={value.relocate} onChange={(e) => onChange({ relocate: e.target.checked })} />
          <div className="grid-2">
            {([["linkedin", "LinkedIn"], ["github", "GitHub"], ["portfolio", t("Portfolio ou site")]] as const).map(([name, label]) => (
              <Field key={name} label={label}>
                <TextInput inputMode="url" maxLength={300} value={links[name]} onChange={(e) => onChange({ links: { ...links, [name]: e.target.value } })} />
              </Field>
            ))}
          </div>
          <p className="muted small">{t("Vos liens sont donnés à une entreprise seulement quand vous postulez chez elle.")}</p>
        </div>
      </FoldCard>
    </>
  );
}
