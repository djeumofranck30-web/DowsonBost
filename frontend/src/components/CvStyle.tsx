import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useId, useState } from "react";
import { patch } from "../api/client";
import type { User } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { msg, t } from "../i18n";
import { Alert, Button, Field } from "./ui";

const MODELS = [
  { value: "classic", label: msg("Classique"), hint: msg("Titre centré, lettres avec empattements") },
  { value: "modern", label: msg("Moderne"), hint: msg("Aligné à gauche, lettres simples") },
  { value: "profession", label: msg("Selon le métier"), hint: msg("Bandeau et couleurs choisis pour votre métier") },
];
/** Same names and tones as `CV_COLORS` on the server. */
const COLORS = [
  { value: "black", label: msg("Noir"), tone: "#1a1a1e" },
  { value: "navy", label: msg("Bleu marine"), tone: "#1f315c" },
  { value: "blue", label: msg("Bleu"), tone: "#1d579b" },
  { value: "green", label: msg("Vert"), tone: "#1c5e46" },
  { value: "burgundy", label: msg("Bordeaux"), tone: "#7a1f34" },
];

/** Look of the CVs and letters, saved at once on the account, and a picture of the result on demand. */
export function CvStyle({ preview, hint }: { preview: () => Promise<Blob | null>; hint: string }) {
  const { user, setUser } = useAuth();
  const id = useId();
  // Number of the picture asked for: 0 before the first one.
  const [asked, setAsked] = useState(0);
  const template = user?.cv_template || "classic";
  const color = user?.cv_color || "navy";

  const save = useMutation({
    mutationFn: (style: { cv_template: string; cv_color: string }) => patch<{ user: User }>("/users/me/cv-style", style),
    onSuccess: (answer) => setUser(answer.user),
  });
  const picture = useQuery({
    queryKey: ["cv-preview", id, asked, template, color],
    queryFn: preview,
    enabled: asked > 0,
    staleTime: Infinity,
    gcTime: 0,
    // The last picture stays while the next one is drawn.
    placeholderData: (previous) => previous,
    retry: false,
  });
  const [url, setUrl] = useState("");
  useEffect(() => {
    if (!picture.data) return;
    const address = URL.createObjectURL(picture.data);
    setUrl(address);
    return () => URL.revokeObjectURL(address);
  }, [picture.data]);

  // Shown while it is being saved.
  const shown = save.isPending ? save.variables : { cv_template: template, cv_color: color };
  const failure = save.error ?? picture.error;
  return (
    <div className="stack">
      <Field label={t("Style du CV")} group>
        <div className="cv-models">
          {MODELS.map((model) => (
            <label key={model.value} className="radio">
              <input
                type="radio"
                name={`${id}-model`}
                checked={shown.cv_template === model.value}
                disabled={save.isPending}
                onChange={() => save.mutate({ cv_template: model.value, cv_color: color })}
              />
              <span>
                {t(model.label)}
                <span className="muted small cv-model-hint">{t(model.hint)}</span>
              </span>
            </label>
          ))}
        </div>
      </Field>
      {shown.cv_template !== "profession" ? (
        <Field label={t("Couleur du nom et des titres")} group>
          <div className="row">
            {COLORS.map(({ value, label, tone }) => (
              <label key={value} className="radio">
                <input
                  type="radio"
                  name={`${id}-color`}
                  checked={shown.cv_color === value}
                  disabled={save.isPending}
                  onChange={() => save.mutate({ cv_template: template, cv_color: value })}
                />
                <span className="cv-color" style={{ background: tone }} aria-hidden="true" />
                <span>{t(label)}</span>
              </label>
            ))}
          </div>
        </Field>
      ) : null}
      <p className="muted small">{hint}</p>
      <div>
        <Button type="button" variant="secondary" busy={picture.isFetching} onClick={() => setAsked((count) => count + 1)}>
          {asked ? t("Actualiser l'aperçu") : t("Voir l'aperçu")}
        </Button>
      </div>
      <Alert>{failure instanceof Error ? failure.message : ""}</Alert>
      {picture.data && url ? <img className="cv-preview" src={url} alt={t("Aperçu du CV")} /> : null}
    </div>
  );
}
