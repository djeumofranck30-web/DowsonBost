import { useInfiniteQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { get } from "../api/client";
import type { SiteReviews } from "../api/siteReviews";
import { useAuth } from "../auth/AuthContext";
import { AuthLayout } from "../components/AuthLayout";
import { SiteReviewList } from "../components/SiteReview";
import { formatNote, Stars } from "../components/Stars";
import { Alert, Button, Loading } from "../components/ui";
import { t } from "../i18n";

/** Every review of the site, and how they are collected: French consumer code, articles D111-17 to D111-19. */
export function ReviewsPage() {
  const { user } = useAuth();
  const { data, error, isLoading, fetchNextPage, hasNextPage, isFetchingNextPage } = useInfiniteQuery({
    queryKey: ["site-reviews", "all"],
    queryFn: ({ pageParam }) => get<SiteReviews>(`/site-reviews?page=${pageParam}`),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => (last.more ? pages.length : undefined),
  });
  const first = data?.pages[0];
  return (
    <AuthLayout title={t("Les avis sur DowsonBost")} subtitle={t("Écrits par des personnes qui ont utilisé le site.")}>
      {isLoading ? <Loading rows={2} /> : null}
      <Alert>{error instanceof Error ? error.message : ""}</Alert>
      {first?.count ? (
        <div className="stack">
          <div className="reviews-average">
            <strong>{formatNote(first.average ?? 0)}</strong>
            <Stars value={first.average ?? 0} size={24} />
            <span className="muted small">{t("Nombre d'avis : {count}", { count: first.count })}</span>
          </div>
          {first.reviews.length ? <SiteReviewList reviews={data?.pages.flatMap((page) => page.reviews) ?? []} /> : null}
          {hasNextPage ? (
            <div>
              <Button type="button" variant="secondary" busy={isFetchingNextPage} onClick={() => void fetchNextPage()}>
                {t("Voir plus d'avis")}
              </Button>
            </div>
          ) : null}
        </div>
      ) : first ? (
        <p>{t("Aucun avis n'est publié pour le moment.")}</p>
      ) : null}
      {first ? (
        <div className="privacy">
          <h2>{t("Comment les avis sont traités")}</h2>
          <ul>
            <li>{t("Qui peut en donner : un compte qui a vraiment utilisé le site, avec une analyse, une candidature, une offre publiée ou un élève inscrit. Un seul avis par compte.")}</li>
            <li>{t("Contrôle : une personne lit chaque commentaire avant sa publication, en {days} jours au plus. Elle peut écrire à son auteur.", { days: first.days })}</li>
            <li>{t("Refus : seulement si le commentaire est contraire aux règles de publication, par exemple une insulte, une donnée personnelle, une publicité ou un faux avis. L'auteur reçoit la raison. Une mauvaise note n'est jamais un motif de refus.")}</li>
            <li>{t("Ordre : du plus récent au plus ancien, quelle que soit la note.")}</li>
            <li>{t("Moyenne : elle compte tous les avis acceptés, même ceux sans commentaire.")}</li>
            <li>{t("Mineurs : avant 18 ans, la note compte mais le commentaire n'est pas publié.")}</li>
            <li>{t("Contrepartie : aucune. Personne n'est payé ni récompensé pour donner un avis.")}</li>
            <li>{t("Modification : l'auteur peut changer ou effacer son avis dans son profil. Un commentaire modifié est relu.")}</li>
            <li>{t("Durée : un avis est gardé {months} mois au plus.", { months: first.months })}</li>
          </ul>
          <p>
            <Link to="/regles">{t("Lire les règles de publication")}</Link>
          </p>
        </div>
      ) : null}
      <div className="auth-links">
        <Link to="/">{user ? t("Retour à l'accueil") : t("Découvrir DowsonBost")}</Link>
      </div>
    </AuthLayout>
  );
}
