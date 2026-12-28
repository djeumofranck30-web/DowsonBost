import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent, type ReactNode } from "react";
import { get, put } from "../api/client";
import { REVIEW_NOTES, type CompanyReview, type CompanyReviews as Reviews } from "../api/company";
import { useReadOnly } from "../auth/readOnly";
import { t } from "../i18n";
import { formatMonth } from "../lib/format";
import { ReportButton } from "./ReportButton";
import { formatNote, Stars } from "./Stars";
import { Alert, Button, Card, TextArea } from "./ui";

const SHOWN = 4;
const OWN = ["company", "reviews"];

function ReviewList({ data, children }: { data: Reviews; children: (review: CompanyReview) => ReactNode }) {
  const [all, setAll] = useState(false);
  return (
    <div className="stack">
      <div className="reviews-top">
        <div className="reviews-average">
          <strong>{formatNote(data.average ?? 0)}</strong>
          <Stars value={data.average ?? 0} size={24} />
          <span className="muted small">{t("{count} avis", { count: data.count })}</span>
        </div>
        <dl className="reviews-notes">
          {Object.entries(REVIEW_NOTES).map(([name, { label }]) => {
            const note = data.notes[name as keyof typeof REVIEW_NOTES] ?? 0;
            return (
              <div key={name}>
                <dt>{t(label)}</dt>
                <dd>
                  <span className="meter" aria-hidden="true">
                    <span className="meter-fill meter-sun" style={{ width: `${note * 20}%` }} />
                  </span>
                  {formatNote(note)}
                </dd>
              </div>
            );
          })}
        </dl>
      </div>
      {data.reviews.length ? (
        <ul className="reviews">
          {(all ? data.reviews : data.reviews.slice(0, SHOWN)).map((review) => (
            <li key={review.id}>
              <p className="review-line">
                <Stars value={review.average} size={17} />
                <span className="muted small">{t("Un candidat, {month}", { month: formatMonth(review.month) })}</span>
              </p>
              <p className="pre">{review.comment}</p>
              {children(review)}
            </li>
          ))}
        </ul>
      ) : null}
      {!all && data.reviews.length > SHOWN ? (
        <div>
          <Button type="button" variant="secondary" onClick={() => setAll(true)}>
            {t("Voir tous les commentaires ({count})", { count: data.reviews.length })}
          </Button>
        </div>
      ) : null}
      <p className="muted small">
        {t("Ces avis viennent de personnes qui ont postulé dans cette entreprise sur DowsonBost. Les plus récents sont en haut. Personne n'est payé pour en écrire, et l'entreprise ne peut pas les effacer.")}
      </p>
    </div>
  );
}

/** On the public page of a company. Nothing while there are too few of them. */
export function CompanyReviews({ id, name, owner }: { id: number; name: string; owner: boolean }) {
  const { data } = useQuery({ queryKey: ["company-reviews", id], queryFn: () => get<Reviews>(`/companies/${id}/reviews`) });
  if (!data?.count) return null;
  return (
    <Card title={t("L'avis des candidats sur le recrutement")}>
      <ReviewList data={data}>
        {(review) => (
          <>
            {review.reply ? <p className="review-reply">{t("Réponse de {company} : {text}", { company: name, text: review.reply })}</p> : null}
            {owner ? null : <ReportButton kind="review" id={review.id} />}
          </>
        )}
      </ReviewList>
    </Card>
  );
}

function Reply({ review }: { review: CompanyReview }) {
  const queryClient = useQueryClient();
  const readOnly = useReadOnly();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState(review.reply);
  const send = useMutation({
    mutationFn: () => put<Reviews>(`/company/reviews/${review.id}/reply`, { reply: text }),
    onSuccess: (answer) => {
      queryClient.setQueryData(OWN, answer);
      setOpen(false);
    },
  });
  if (!open) {
    return (
      <>
        {review.reply ? <p className="review-reply">{t("Votre réponse : {text}", { text: review.reply })}</p> : null}
        <div className="row links">
          {readOnly ? null : (
            <button type="button" className="link-button" onClick={() => setOpen(true)}>
              {review.reply ? t("Modifier la réponse") : t("Répondre")}
            </button>
          )}
          <ReportButton kind="review" id={review.id} />
        </div>
      </>
    );
  }
  return (
    <form
      className="stack"
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        send.mutate();
      }}
    >
      <TextArea rows={3} maxLength={1000} aria-label={t("Votre réponse, visible par tous")} placeholder={t("Votre réponse, visible par tous")} value={text} onChange={(e) => setText(e.target.value)} />
      <Alert>{send.error instanceof Error ? send.error.message : ""}</Alert>
      <div className="row">
        <Button type="submit" busy={send.isPending}>
          {t("Publier la réponse")}
        </Button>
        <Button type="button" variant="secondary" onClick={() => setOpen(false)}>
          {t("Annuler")}
        </Button>
      </div>
    </form>
  );
}

/** For the company: the same figures as everybody, and a word to answer. */
export function ReviewsToAnswer() {
  const { data } = useQuery({ queryKey: OWN, queryFn: () => get<Reviews>("/company/reviews") });
  if (!data) return null;
  return (
    <Card title={t("L'avis des candidats sur vos recrutements")}>
      {data.count ? (
        <ReviewList data={data}>{(review) => <Reply key={review.reply} review={review} />}</ReviewList>
      ) : (
        <p className="muted">
          {t("Les avis apparaissent ici, et sur votre page, dès que {count} candidats en ont donné un. Répondre vite à chaque candidature est le meilleur moyen d'en recevoir de bons.", { count: data.least })}
        </p>
      )}
    </Card>
  );
}
