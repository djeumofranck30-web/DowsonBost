import { useMutation, useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { profileProgress, type Background, type CvReading } from "../api/background";
import { get, post } from "../api/client";
import type { ActiveCv, User } from "../api/types";
import { t } from "../i18n";
import { keepPendingCv } from "../lib/pendingCv";
import { Collapse } from "./Collapse";
import { LinkedInImport } from "./LinkedInImport";
import { Alert, Button, Card, openCard } from "./ui";

export function ProfileMeter({ percent }: { percent: number }) {
  return (
    <div className="meter" role="progressbar" aria-label={t("Profil complet à {percent} %", { percent })} aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100}>
      <div className="meter-fill meter-profile" style={{ width: `${percent}%` }} />
    </div>
  );
}

/** How far the profile is, the next useful step, and the CV that fills it in. */
export function ProfileProgress({
  user,
  background,
  onRead,
  onImport,
}: {
  user: User;
  background: Background;
  /** Fills in the empty parts. */
  onRead: (found: CvReading) => void;
  /** With the whole profile, completed with the parts the candidate chose. */
  onImport: (found: CvReading) => void;
}) {
  const { percent, next } = profileProgress(user, background);
  const analysed = useQuery({
    queryKey: ["me", "cv"],
    queryFn: () => get<{ document: ActiveCv | null }>("/me/cv").then((r) => r.document),
  }).data;
  const [linkedin, setLinkedin] = useState(() => new URLSearchParams(window.location.search).has("linkedin"));
  const input = useRef<HTMLInputElement>(null);
  const read = useMutation({
    mutationFn: async (file: File | null) => {
      if (!file) return post<CvReading>("/me/background/from-cv");
      const form = new FormData();
      form.append("file", file);
      const found = await post<CvReading>("/me/background/from-cv", form);
      keepPendingCv(user.email, file); // ready for the first analysis
      return found;
    },
    onSuccess: onRead,
  });

  return (
    <Card title={t("Profil complet à {percent} %", { percent })} voice="progress">
      <div className="stack">
        <ProfileMeter percent={percent} />
        <p>
          {next ? next.advice : t("Votre profil est complet. Pensez à le mettre à jour quand votre situation change.")}{" "}
          {next ? (
            <button type="button" className="link-button" onClick={() => openCard(next.card)}>
              {t("Compléter")}
            </button>
          ) : null}
        </p>
        <p className="muted small">{t("Rien n'est obligatoire et vous seul voyez ce pourcentage. Un profil détaillé aide les entreprises à vous trouver.")}</p>
        <div className="row">
          <Button type="button" busy={read.isPending} onClick={() => input.current?.click()}>
            {t("Remplir avec mon CV")}
          </Button>
          {analysed?.extracted_text ? (
            <Button type="button" variant="secondary" disabled={read.isPending} onClick={() => read.mutate(null)}>
              {t("Reprendre le CV de ma dernière analyse")}
            </Button>
          ) : null}
          <Button type="button" variant="secondary" aria-expanded={linkedin} onClick={() => setLinkedin(!linkedin)}>
            {t("Importer depuis LinkedIn")}
          </Button>
        </div>
        <Collapse open={linkedin}>
          <LinkedInImport background={background} onAdd={onImport} />
        </Collapse>
        <input
          ref={input}
          type="file"
          hidden
          aria-label={t("CV à lire")}
          accept=".pdf,.docx"
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (file) read.mutate(file);
          }}
        />
        <p className="muted small">{t("PDF ou Word. DowsonBost le lit avec l'aide de l'IA et remplit seulement les rubriques vides.")}</p>
        {read.isPending ? <Alert kind="info">{t("Lecture de votre CV… Cela prend quelques secondes.")}</Alert> : null}
        <Alert>{read.error instanceof Error ? read.error.message : ""}</Alert>
        {read.isSuccess ? <Alert kind="success">{t("Votre CV est lu. Vérifiez chaque rubrique, corrigez si besoin, puis enregistrez.")}</Alert> : null}
      </div>
    </Card>
  );
}
