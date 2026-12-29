import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { del, put } from "../api/client";
import { OWN_REVIEW, useOwnSiteReview, type OwnSiteReview, type SiteReview } from "../api/siteReviews";
import { useAuth } from "../auth/AuthContext";
import { msg, t } from "../i18n";
import { formatDate, formatMonth } from "../lib/format";
import { ReportButton } from "./ReportButton";
import { Stars, StarInput } from "./Stars";
import { Alert, Button, Card, Field, FoldCard, TextArea } from "./ui";

const TITLE = msg("Votre avis sur DowsonBost");

function ReviewForm({ own, onLater }: { own: OwnSiteReview; onLater?: () => void }) {
  const queryClient = useQueryClient();
  const { review } = own;
  const [note, setNote] = useState(review?.note ?? 0);
  const [comment, setComment] = useState(review?.comment ?? "");
  const [thanks, setThanks] = useState(false);
  const store = (answer: OwnSiteReview) => queryClient.setQueryData(OWN_REVIEW, answer);
  const save = useMutation({
    mutationFn: () => put<OwnSiteReview>("/me/site-review", { note, comment }),
    onSuccess: (answer) => {
      setThanks(true);
      store(answer);
    },
  });
  const remove = useMutation({
    mutationFn: () => del<OwnSiteReview>("/me/site-review"),
    onSuccess: (answer) => {
      setThanks(false);
      setNote(0);
      setComment("");
      store(answer);
    },
  });
  const problem = save.error ?? remove.error;
  return (
    <form
      className="stack"
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        save.mutate();
      }}
    >
      {thanks && review?.status !== "refused" ? <Alert kind="success">{t("Merci ! Votre avis est enregistré.")}</Alert> : null}
      {review?.status === "refused" ? (
        <Alert>
          {t("Votre commentaire n'a pas été accepté. La raison est dans votre page Aide. Vous pouvez l'écrire autrement.")} <Link to="/support">{t("Lire la raison")}</Link>
        </Alert>
      ) : null}
      <StarInput label={t("Quelle note donnez-vous à DowsonBost ?")} value={note} onChange={setNote} />
      <Field label={t("Ce qui vous a plu, ce qu'il faut améliorer (facultatif)")} hint={t("Ne donnez ni nom, ni téléphone, ni adresse.")}>
        <TextArea rows={4} maxLength={1000} value={comment} onChange={(event) => setComment(event.target.value)} />
      </Field>
      <p className="muted small">
        {own.comment_private
          ? t("Notre équipe lit chaque avis. Votre commentaire reste privé, car vous avez moins de 18 ans ou votre âge n'est pas indiqué. Seule votre note pourra compter dans la moyenne du site.")
          : t("Notre équipe lit chaque avis. Votre note et votre commentaire pourront paraître sur le site, sans votre nom. Vous pouvez les changer ou les effacer quand vous voulez.")}{" "}
        <Link to="/avis">{t("Comment les avis sont traités")}</Link>
      </p>
      <Alert>{problem instanceof Error ? problem.message : ""}</Alert>
      <div className="row">
        <Button type="submit" busy={save.isPending}>
          {review ? t("Enregistrer") : t("Donner mon avis")}
        </Button>
        {review ? (
          <Button type="button" variant="secondary" busy={remove.isPending} onClick={() => remove.mutate()}>
            {t("Effacer mon avis")}
          </Button>
        ) : null}
        {onLater && !review ? (
          <Button type="button" variant="secondary" onClick={onLater}>
            {t("Plus tard")}
          </Button>
        ) : null}
      </div>
    </form>
  );
}

/** In the profile, to write, change or erase one's review. */
export function SiteReviewCard() {
  const { data } = useOwnSiteReview();
  return (
    <FoldCard title={t(TITLE)} summary={t("Une note de 1 à 5 étoiles")}>
      {data?.can_review ? <ReviewForm own={data} /> : null}
      {data && !data.can_review ? (
        <p className="muted">{t("Vous pourrez donner votre avis après votre première analyse, candidature, offre publiée ou inscription d'élève.")}</p>
      ) : null}
    </FoldCard>
  );
}

const LATER_DAYS = 30;

/** On the home page of those who have used the site and said nothing yet. "Later" hides it for a month. */
export function SiteReviewPrompt() {
  const { user } = useAuth();
  const key = `dowsonbost.review-later.${user?.id ?? 0}`;
  const [asked] = useState(() => Date.now() - Number(localStorage.getItem(key) ?? 0) > LATER_DAYS * 86_400_000);
  const [later, setLater] = useState(false);
  const [writing, setWriting] = useState(false);
  const { data } = useOwnSiteReview();
  if (!asked || later || !data?.can_review || (data.review && !writing)) return null;
  return (
    <Card title={t(TITLE)}>
      <div onChange={() => setWriting(true)}>
        <ReviewForm
          own={data}
          onLater={() => {
            localStorage.setItem(key, String(Date.now()));
            setLater(true);
          }}
        />
      </div>
    </Card>
  );
}

const AUTHORS: Record<SiteReview["kind"], string> = { candidate: msg("Un candidat"), company: msg("Une entreprise"), school: msg("Une école") };

/** Reviews of the site, for everybody: on the home page and on the page of the reviews. */
export function SiteReviewList({ reviews }: { reviews: SiteReview[] }) {
  return (
    <ul className="reviews">
      {reviews.map((one) => (
        <li key={one.id}>
          <p className="review-line">
            <Stars value={one.note} size={17} />
            <strong>{t(AUTHORS[one.kind])}</strong>
            <span className="muted small">
              {t("publié le {date}, site utilisé en {month}", { date: formatDate(one.published_at, false), month: formatMonth(one.used) })}
              {one.changed_at ? ` · ${t("modifié le {date}", { date: formatDate(one.changed_at, false) })}` : ""}
            </span>
          </p>
          <p className="pre" lang={one.locale}>
            {one.comment}
          </p>
          <ReportButton kind="site_review" id={one.id} />
        </li>
      ))}
    </ul>
  );
}
