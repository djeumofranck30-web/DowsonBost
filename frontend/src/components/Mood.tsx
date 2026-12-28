import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { post } from "../api/client";
import type { Mood, NewJob } from "../api/newJob";
import { msg, t } from "../i18n";
import { formatDate } from "../lib/format";
import { isoDay } from "../lib/trial";
import { Alert, Button, Card, Field, TextArea } from "./ui";

const MOODS = [msg("Très difficile"), msg("Difficile"), msg("Moyen"), msg("Bien"), msg("Très bien")];
const MOUTHS = ["M8 17q4-4.500 8 0", "M8.500 16q3.500-2 7 0", "M8.500 15.500h7", "M8.500 14.500q3.500 2.500 7 0", "M7.500 14q4.500 5 9 0"];
const SHOWN = 12;

export function Face({ mood, size = 40 }: { mood: number; size?: number }) {
  return (
    <svg className={`face face-${mood}`} viewBox="0 0 24 24" width={size} height={size} aria-hidden="true">
      <circle cx="12" cy="12" r="11" />
      <path d="M8.600 9.300v.9M15.400 9.300v.9" />
      <path d={MOUTHS[mood - 1]} />
    </svg>
  );
}

/** The last answers, as a line of faces that goes up and down. */
function MoodLine({ moods }: { moods: Mood[] }) {
  const shown = moods.slice(-SHOWN);
  const width = 60;
  const at = (mood: number) => 112 - mood * 20;
  return (
    <div className="mood-line" role="group" aria-label={t("Vos dernières réponses")} tabIndex={0}>
      <div className="mood-track" style={{ width: shown.length * width }}>
        <svg width={shown.length * width} height={124} aria-hidden="true">
          <polyline points={shown.map(({ mood }, index) => `${index * width + width / 2},${at(mood)}`).join(" ")} />
        </svg>
        <ul>
          {shown.map(({ day, mood, note }, index) => (
            <li key={day} style={{ left: index * width, top: at(mood) - 16, animationDelay: `${index * 60}ms` }} title={note || undefined}>
              <Face mood={mood} size={32} />
              <span className="sr-only">{`${formatDate(day, false)} : ${t(MOODS[mood - 1])}. ${note}`}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

function answerTo(mood: number, before: Mood | undefined): string {
  if (mood <= 2 && before && before.mood <= 2) return t("Deux fois de suite, c'est dur. N'attendez pas la fin de l'essai : parlez-en à votre responsable, à un collègue de confiance ou au médecin du travail.");
  if (mood <= 2) return t("Les débuts sont souvent fatigants. Notez ce qui bloque : c'est la première chose à dire à votre responsable.");
  if (mood === 3) return t("C'est noté. Quelle est la petite chose qui rendrait la semaine prochaine meilleure ?");
  return t("Super ! Notez ce qui s'est bien passé : ce sera utile le jour du point avec votre responsable.");
}

/** How it goes, for oneself. */
export function MoodCard({ job, onSaved }: { job: NewJob; onSaved: (job: NewJob) => void }) {
  const today = isoDay(new Date());
  const said = job.moods.find((item) => item.day === today);
  const [mood, setMood] = useState(said?.mood ?? 0);
  const [note, setNote] = useState(said?.note ?? "");
  const save = useMutation({
    mutationFn: () => post<{ job: NewJob }>("/me/new-job/moods", { mood, note, day: today }),
    onSuccess: (saved) => onSaved(saved.job),
  });
  const saved = said?.mood === mood && said.note === note.trim();
  return (
    <Card title={t("Comment ça se passe en ce moment ?")} voice="mood">
      <div className="stack">
        <div className="moods" role="radiogroup" aria-label={t("Comment ça se passe en ce moment ?")}>
          {MOODS.map((label, index) => (
            <label key={label} className={mood === index + 1 ? "mood-on" : ""}>
              <input type="radio" name="mood" className="sr-only" checked={mood === index + 1} onChange={() => setMood(index + 1)} />
              <Face mood={index + 1} />
              <span>{t(label)}</span>
            </label>
          ))}
        </div>
        {mood ? (
          <div className="stack mood-note">
            <Field label={t("Une note pour vous (facultatif)")}>
              <TextArea rows={2} maxLength={600} value={note} onChange={(event) => setNote(event.target.value)} />
            </Field>
            {saved ? (
              <Alert kind={mood <= 2 ? "info" : "success"}>{answerTo(mood, job.moods.filter((item) => item.day < today).at(-1))}</Alert>
            ) : (
              <div>
                <Button type="button" busy={save.isPending} onClick={() => save.mutate()}>
                  {t("Garder ma réponse")}
                </Button>
              </div>
            )}
          </div>
        ) : null}
        <Alert>{save.error instanceof Error ? save.error.message : ""}</Alert>
        {job.moods.length > 1 ? <MoodLine moods={job.moods} /> : null}
        <p className="muted small">{t("Vous seul lisez ces réponses : ni votre employeur, ni votre école, ni les entreprises du site.")}</p>
      </div>
    </Card>
  );
}
