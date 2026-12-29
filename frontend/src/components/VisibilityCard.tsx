import { useMutation } from "@tanstack/react-query";
import { put } from "../api/client";
import { SEARCH_STATUSES } from "../api/company";
import { useAuth } from "../auth/AuthContext";
import { t } from "../i18n";
import { useArrival } from "../lib/arrival";
import { Alert, Card, Checkbox, Field } from "./ui";

/** Companies only find the candidates who say yes here. */
export function VisibilityCard() {
  const { user, setUser } = useAuth();
  useArrival("visibilite");
  const change = useMutation({
    mutationFn: (visible: boolean) => put<{ visible: boolean }>("/me/visibility", { visible }),
    onSuccess: ({ visible }) => {
      if (user) setUser({ ...user, visible_to_companies: visible });
    },
  });
  const visible = Boolean(user?.visible_to_companies);
  const status = useMutation({
    mutationFn: (value: string) => put<{ status: string }>("/me/search-status", { status: value }),
    onSuccess: (saved) => {
      if (user) setUser({ ...user, search_status: saved.status });
    },
  });
  const current = user?.search_status ?? "";
  const effect: Record<string, string> = {
    available: t("Les entreprises voient que vous êtes disponible, et peuvent chercher seulement les candidats disponibles."),
    open: t("Les entreprises voient que vous avez un poste mais restez ouvert aux propositions."),
    closed: t("Les entreprises ne vous trouvent plus dans leur recherche. Vos candidatures et vos messages continuent."),
  };
  return (
    <Card id="visibilite" title={t("Être trouvé par les entreprises")} voice="visibility">
      <div className="stack">
        <Checkbox
          label={t("J'accepte que les entreprises validées voient mon profil et m'écrivent")}
          checked={visible}
          busy={change.isPending}
          onChange={(e) => change.mutate(e.target.checked)}
        />
        <p className="muted small">
          {t("Elles voient votre prénom, l'initiale de votre nom, le métier visé, vos lieux de recherche, votre niveau, vos compétences, vos langues, votre disponibilité et les rubriques du profil que vous choisissez de montrer. Jamais votre e-mail, votre téléphone, vos liens ni votre CV, sauf si vous postulez. Vous pouvez changer d'avis à tout moment.")}
        </p>
        <Field label={t("Où en êtes-vous ?")} hint={visible || current === "closed" ? effect[current] : t("Les entreprises verront votre réponse seulement si vous acceptez d'être visible.")} group>
          <div className="chips">
            {Object.entries(SEARCH_STATUSES).map(([value, label]) => (
              <button
                type="button"
                key={value}
                className={`chip ${current === value ? "chip-on" : ""}`}
                aria-pressed={current === value}
                disabled={status.isPending}
                onClick={() => status.mutate(value)}
              >
                {t(label)}
              </button>
            ))}
          </div>
        </Field>
        <Alert>{[change.error, status.error].map((error) => (error instanceof Error ? error.message : "")).join("")}</Alert>
      </div>
    </Card>
  );
}
