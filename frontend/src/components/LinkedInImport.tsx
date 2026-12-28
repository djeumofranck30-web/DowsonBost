import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { addParts, IMPORTABLE, newParts, type Background, type CvReading, type Importable } from "../api/background";
import { post } from "../api/client";
import { msg, t } from "../i18n";
import { Icon } from "./Icon";
import { Alert, Button, Checkbox, FileDrop } from "./ui";

const PARTS: Record<Importable, string> = {
  headline: msg("Titre du profil"),
  summary: msg("Présentation"),
  experiences: msg("Expériences"),
  education: msg("Formations"),
  skills: msg("Compétences"),
  languages: msg("Langues"),
  certifications: msg("Certifications"),
  projects: msg("Projets"),
  volunteering: msg("Bénévolat"),
};

const isPdf = (file: File) => file.type === "application/pdf" || /\.pdf$/i.test(file.name);

/** A few words of what is about to be added. */
function sample(found: Background, part: Importable): string {
  const value = found[part];
  if (typeof value === "string") return value;
  const names = value.map((item) => ("title" in item ? item.title : "degree" in item ? item.degree || item.school : "role" in item ? item.role : item.name));
  return names.slice(0, 3).join(", ") + (names.length > 3 ? "…" : "");
}

/** Reads the archive or the PDF that LinkedIn gives to its member, then adds the parts they choose to the form. */
export function LinkedInImport({ background, onAdd }: { background: Background; onAdd: (found: CvReading) => void }) {
  const [left, setLeft] = useState<Importable[]>([]);
  const [added, setAdded] = useState(false);
  const read = useMutation({
    mutationFn: (files: File[]) => {
      const form = new FormData();
      const pdf = files.find(isPdf);
      if (pdf) {
        form.append("file", pdf);
        return post<CvReading>("/me/background/from-cv", form);
      }
      files.forEach((file) => form.append("files", file));
      return post<CvReading>("/me/background/from-linkedin", form);
    },
    onMutate: () => {
      setLeft([]);
      setAdded(false);
    },
  });
  // Only what the profile does not hold yet.
  const fresh = read.data ? newParts(background, read.data.background) : null;
  const parts = fresh ? IMPORTABLE.filter((part) => fresh[part].length > 0) : [];
  const chosen = parts.filter((part) => !left.includes(part));

  function add() {
    if (!read.data || !fresh) return;
    onAdd({ ...read.data, background: addParts(background, fresh, chosen) });
    setAdded(true);
  }

  return (
    <div className="stack linkedin">
      <ol className="linkedin-steps">
        <li>
          {t("Ouvrez la page de vos données sur LinkedIn, puis demandez votre archive.")}{" "}
          <a href="https://www.linkedin.com/mypreferences/d/download-my-data" target="_blank" rel="noopener noreferrer">
            {t("Ouvrir LinkedIn")} ↗
          </a>
        </li>
        <li>{t("LinkedIn vous écrit quand elle est prête. Téléchargez le fichier ZIP.")}</li>
        <li>{t("Déposez-le ici, sans l'ouvrir.")}</li>
      </ol>
      <p className="muted small">{t("Pressé ? Sur votre profil LinkedIn, choisissez « Enregistrer au format PDF » et déposez ce PDF : il est lu tout de suite, par une intelligence artificielle.")}</p>
      <label className="field">
        <span className="field-label">{t("Fichier de LinkedIn")}</span>
        <FileDrop
          text={read.isPending ? t("Lecture en cours…") : t("Déposez le ZIP ou le PDF, ou cliquez pour le choisir")}
          accept=".zip,.csv,.pdf"
          multiple
          disabled={read.isPending}
          onChange={(event) => {
            const files = Array.from(event.target.files ?? []);
            event.target.value = "";
            if (files.length) read.mutate(files);
          }}
        />
      </label>
      <p className="muted small">{t("Jamais votre mot de passe LinkedIn. Dans l'archive, seuls votre parcours et vos compétences sont lus : ni vos messages, ni vos contacts. Le fichier n'est pas gardé.")}</p>
      <Alert>{read.error instanceof Error ? read.error.message : ""}</Alert>
      {fresh && added ? <Alert kind="success">{t("Ajouté au formulaire. Vérifiez chaque rubrique, puis enregistrez votre profil.")}</Alert> : null}
      {fresh && !added && !parts.length ? <Alert kind="info">{t("Tout ce que LinkedIn contient est déjà dans votre profil.")}</Alert> : null}
      {fresh && !added && parts.length ? (
        <div className="confirm stack">
          <p>
            <strong>{t("Voici ce que nous avons trouvé. Que voulez-vous ajouter ?")}</strong>
          </p>
          <ul className="linkedin-parts">
            {parts.map((part, index) => (
              <li key={part} style={{ animationDelay: `${index * 80}ms` }}>
                <Checkbox
                  label={Array.isArray(fresh[part]) ? `${t(PARTS[part])} (${fresh[part].length})` : t(PARTS[part])}
                  checked={chosen.includes(part)}
                  onChange={(event) => setLeft(event.target.checked ? left.filter((other) => other !== part) : [...left, part])}
                />
                <span className="muted small">{sample(fresh, part)}</span>
              </li>
            ))}
          </ul>
          <div>
            <Button type="button" disabled={!chosen.length} onClick={add}>
              <Icon name="check" size={18} /> {t("Ajouter à mon profil")}
            </Button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
