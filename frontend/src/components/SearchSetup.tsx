import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import type { CvReading } from "../api/background";
import { patch, post } from "../api/client";
import { profilePayload, areaIsBlank, searchAreaFromUser, validateSearchArea } from "../api/profile";
import type { User } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { t } from "../i18n";
import { AreaPicker, useCountrySchemas } from "./AreaPicker";
import { areaOfCities, CityField, type City } from "./CityField";
import { SearchFields, searchValuesFrom } from "./SearchFields";
import { Alert, Button, Card, Field, FileDrop } from "./ui";

interface Props {
  user: User;
  /** The CV of the first analysis. Not asked for when the account already has one. */
  file: File | null;
  onFile: (file: File | null) => void;
  hasCv: boolean;
  maxMb: number;
  /** The search is saved: the analysis can start. */
  onReady: () => void;
}

/** First visit: the CV, then the search it already fills in, then the offers. */
export function SearchSetup({ user, file, onFile, hasCv, maxMb, onReady }: Props) {
  const { setUser } = useAuth();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState(() => searchValuesFrom(user));
  const [area, setArea] = useState(() => {
    const saved = searchAreaFromUser(user);
    // A department is enough to start; cities can still be picked.
    if (!areaIsBlank(saved)) return saved;
    const intl = Object.fromEntries(Object.entries(saved.intl).map(([country, geo]) => [country, { ...geo, all_cities: true }]));
    return { ...saved, france: { ...saved.france, all_cities: true }, intl };
  });
  const schemas = useCountrySchemas(area.countries);
  // In France, a city is enough. The full choice stays one click away, and is shown to those who already used it.
  const [byCity, setByCity] = useState(() => areaIsBlank(searchAreaFromUser(user)) && area.countries[0] === "France");
  const [cities, setCities] = useState<City[]>([]);
  const [error, setError] = useState("");
  const read = useMutation({
    mutationFn: (cv: File) => {
      const form = new FormData();
      form.append("file", cv);
      return post<CvReading>("/me/background/from-cv", form);
    },
    // What was typed meanwhile stays.
    onSuccess: (found) =>
      setSearch((current) => ({
        ...current,
        target_job_title: current.target_job_title || found.target_job_title,
        experience_level: current.experience_level || found.experience_level,
      })),
  });
  const save = useMutation({
    mutationFn: () => patch<{ user: User }>("/users/me", profilePayload(user, { ...search, area, ...(byCity && cities.length ? { home_city: cities[0].name } : {}) })),
    onSuccess: (res) => {
      setUser(res.user);
      queryClient.invalidateQueries({ queryKey: ["workspace"] });
      onReady();
    },
  });

  function choose(cv: File | undefined) {
    if (!cv) return;
    const tooBig = cv.size > maxMb * 1024 * 1024;
    setError(tooBig ? t("Le fichier dépasse {size} Mo.", { size: maxMb }) : "");
    if (tooBig) return;
    onFile(cv);
    read.mutate(cv);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    const problem = byCity && !cities.length ? t("Écrivez votre ville, puis choisissez-la dans la liste.") : validateSearchArea(area, schemas);
    setError(problem ?? "");
    if (!problem) save.mutate();
  }

  return (
    <Card title={file || hasCv ? t("Que cherchez-vous ?") : t("Commencez par votre CV")} voice="setup">
      <form className="stack" onSubmit={submit}>
        {file ? (
          <p className="row">
            <span>{file.name}</span>
            <button type="button" className="link-button" onClick={() => onFile(null)}>
              {t("Changer")}
            </button>
          </p>
        ) : hasCv ? null : (
          <Field label={t("CV (PDF ou Word)")} hint={t("Fichier .pdf ou .docx, {size} Mo maximum", { size: maxMb })}>
            <FileDrop
              text={t("Déposez votre CV ici ou cliquez pour le choisir")}
              accept=".pdf,.docx"
              onChange={(e) => choose(e.target.files?.[0])}
            />
          </Field>
        )}
        {file || hasCv ? (
          <>
            {read.isPending ? <Alert kind="info">{t("Lecture de votre CV… Cela prend quelques secondes.")}</Alert> : null}
            {read.isError ? <Alert kind="info">{t("Votre CV n'a pas pu remplir cette page. Indiquez vous-même votre métier et votre expérience.")}</Alert> : null}
            <p className="muted">
              {read.data?.target_job_title
                ? t("Votre CV a rempli le métier et l'expérience : corrigez-les si besoin, puis dites où vous cherchez.")
                : t("Une seule fois, pour trouver les bonnes offres. Vous pourrez tout changer dans votre profil.")}
            </p>
            <SearchFields value={search} onChange={setSearch} />
            {byCity ? (
              <>
                <CityField
                  value={cities}
                  onChange={(next, wide) => {
                    setCities(next);
                    setError("");
                    setArea({ ...area, france: areaOfCities(next, wide) });
                  }}
                />
                <div>
                  <button type="button" className="link-button" onClick={() => setByCity(false)}>
                    {t("Une région entière ou un autre pays")}
                  </button>
                </div>
              </>
            ) : (
              <AreaPicker value={area} onChange={setArea} />
            )}
          </>
        ) : null}
        <Alert>{error || (save.error instanceof Error ? save.error.message : "")}</Alert>
        {file || hasCv ? (
          <div>
            <Button type="submit" busy={save.isPending}>
              {t("Voir mes offres")}
            </Button>
          </div>
        ) : (
          <p className="muted small">{t("DowsonBost le lit avec l'aide de l'IA pour remplir votre recherche. Vous vérifiez avant de continuer.")}</p>
        )}
      </form>
    </Card>
  );
}
