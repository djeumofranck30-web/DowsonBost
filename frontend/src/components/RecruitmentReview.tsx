import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { del, put } from "../api/client";
import { REVIEW_NOTES, type OwnReview, type ReviewNotes } from "../api/company";
import { t } from "../i18n";
import { Collapse } from "./Collapse";
import { Stars, StarInput } from "./Stars";
import { Alert, Button, Field, TextArea } from "./ui";

interface Props {
  company: { id: number; name: string };
  review: OwnReview | null;
}

const problem = (error: unknown) => (error instanceof Error ? error.message : "");

function ReviewForm({ company, review, onDone }: Props & { onDone: () => void }) {
  const queryClient = useQueryClient();
  const [notes, setNotes] = useState<ReviewNotes>({ clarity: review?.clarity ?? 0, speed: review?.speed ?? 0, respect: review?.respect ?? 0 });
  const [comment, setComment] = useState(review?.comment ?? "");
  const refresh = async () => {
    for (const key of [["company-applications"], ["company-offers"]]) await queryClient.invalidateQueries({ queryKey: key });
    onDone();
  };
  const save = useMutation({ mutationFn: () => put(`/me/reviews/${company.id}`, { ...notes, comment }), onSuccess: refresh });
  const remove = useMutation({ mutationFn: () => del(`/me/reviews/${company.id}`), onSuccess: refresh });
  return (
    <form
      className="review-form stack"
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        save.mutate();
      }}
    >
      {Object.entries(REVIEW_NOTES).map(([name, { question }]) => (
        <StarInput key={name} label={t(question)} value={notes[name as keyof ReviewNotes]} onChange={(note) => setNotes({ ...notes, [name]: note })} />
      ))}
      <Field label={t("Un mot pour les prochains candidats (facultatif)")} hint={t("Parlez du déroulement, sans nommer personne ni dire qui vous êtes.")}>
        <TextArea rows={3} maxLength={1000} value={comment} onChange={(e) => setComment(e.target.value)} />
      </Field>
      <p className="muted small">
        {t("Votre avis paraît sans votre nom, avec le mois seulement, dès que trois candidats ont donné le leur. L'entreprise peut répondre, pas l'effacer.")}
      </p>
      <Alert>{problem(save.error ?? remove.error)}</Alert>
      <div className="row">
        <Button type="submit" busy={save.isPending}>
          {review ? t("Enregistrer") : t("Donner mon avis")}
        </Button>
        {review ? (
          <Button type="button" variant="secondary" busy={remove.isPending} onClick={() => remove.mutate()}>
            {t("Effacer mon avis")}
          </Button>
        ) : null}
        <Button type="button" variant="secondary" onClick={onDone}>
          {t("Annuler")}
        </Button>
      </div>
    </form>
  );
}

/** What a candidate says about the way one company recruits: their own review, to write, change or delete. */
export function MyReview({ company, review }: Props) {
  const [open, setOpen] = useState(false);
  if (review?.removed) {
    return <p className="muted small">{t("Votre avis a été retiré par l'administrateur, car il ne respectait pas les règles de publication.")}</p>;
  }
  return (
    <div className="my-review">
      {review && !open ? (
        <div className="review-line">
          <Stars value={(review.clarity + review.speed + review.respect) / 3} />
          <span className="muted small">{t("Votre avis sur ce recrutement")}</span>
          <button type="button" className="link-button" onClick={() => setOpen(true)}>
            {t("Modifier mon avis")}
          </button>
        </div>
      ) : null}
      {review?.reply && !open ? <p className="review-reply">{t("Réponse de {company} : {text}", { company: company.name, text: review.reply })}</p> : null}
      {review || open ? null : (
        <button type="button" className="btn btn-secondary btn-small" onClick={() => setOpen(true)}>
          {t("Comment s'est passé ce recrutement ?")}
        </button>
      )}
      <Collapse open={open}>
        <ReviewForm key={String(open)} company={company} review={review} onDone={() => setOpen(false)} />
      </Collapse>
    </div>
  );
}
