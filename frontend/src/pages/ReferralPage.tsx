import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { put } from "../api/client";
import { invitationPath, useReferrals, type ReferralHome } from "../api/referrals";
import { useAuth } from "../auth/AuthContext";
import { CopyButton } from "../components/CopyButton";
import { Empty } from "../components/Empty";
import { Icon } from "../components/Icon";
import { Alert, Button, Card, Field, Loading, PageProblem, TextArea, TextInput } from "../components/ui";
import { msg, t } from "../i18n";
import { celebrate } from "../lib/confetti";
import { formatDate } from "../lib/format";
import { useCountUp } from "../lib/motion";

const BADGES = [
  { at: 1, name: msg("Coup de pouce") },
  { at: 3, name: msg("Bon camarade") },
  { at: 5, name: msg("Passeur") },
  { at: 10, name: msg("Ambassadeur") },
];

function Badges({ count }: { count: number }) {
  const shown = useCountUp(count, 800);
  const next = BADGES.find(({ at }) => at > count);
  // The badges are evenly spaced: the bar fills in up to the last one won, plus the share of the way to the next.
  const won = BADGES.filter(({ at }) => at <= count).length;
  const from = won ? BADGES[won - 1].at : 0;
  const share = next ? (won + (count - from) / (next.at - from) - 0.5) / BADGES.length : 1;
  return (
    <section className="referral-badges" data-voice="badges">
      <p className="referral-count">
        <strong>{shown}</strong> {count > 1 ? t("amis vous ont suivi") : t("ami vous a suivi")}
      </p>
      <div className="referral-track">
        <span className="referral-bar" style={{ width: `${Math.max(0, share) * 100}%` }} aria-hidden="true" />
        <ol>
          {BADGES.map(({ at, name }, index) => (
            <li key={at} className={at <= count ? "badge-won" : ""} style={{ animationDelay: `${300 + index * 150}ms` }}>
              <span className="badge-medal">{at <= count ? <Icon name="check" size={24} /> : at}</span>
              <span>{t(name)}</span>
              <span className="sr-only">{at <= count ? t("obtenu") : t("à {count} amis", { count: at })}</span>
            </li>
          ))}
        </ol>
      </div>
      <p className="small">
        {next
          ? next.at - count === 1
            ? t("Encore 1 ami pour le badge « {badge} ».", { badge: t(next.name) })
            : t("Encore {count} amis pour le badge « {badge} ».", { count: next.at - count, badge: t(next.name) })
          : t("Vous avez tous les badges. Merci pour tous ceux que vous aidez !")}
      </p>
    </section>
  );
}

function Share({ home }: { home: ReferralHome }) {
  const firstName = useAuth().user?.full_name?.split(" ")[0] ?? "";
  const link = `${window.location.origin}${invitationPath(home.code)}`;
  const [message, setMessage] = useState(() =>
    [t("Salut !"), t("Je cherche du travail avec DowsonBost : le site lit le CV, trouve les offres qui vont avec et aide à préparer l'entretien. C'est gratuit, essaie : {link}", { link }), firstName]
      .filter(Boolean)
      .join("\n"),
  );
  const text = encodeURIComponent(message);
  return (
    <Card title={t("Inviter un ami")} voice="invite">
      <div className="stack">
        <Field label={t("Votre message")} hint={t("Changez-le comme vous voulez. C'est vous qui l'envoyez : DowsonBost n'écrit jamais à vos amis.")}>
          <TextArea rows={5} value={message} onChange={(event) => setMessage(event.target.value)} />
        </Field>
        <div className="row">
          <a className="btn btn-primary" href={`https://wa.me/?text=${text}`} target="_blank" rel="noopener noreferrer">
            {t("Envoyer par WhatsApp")} ↗
          </a>
          <a className="btn btn-secondary" href={`sms:?&body=${text}`}>
            {t("Par SMS")}
          </a>
          <a className="btn btn-secondary" href={`mailto:?subject=${encodeURIComponent(t("Un site pour trouver du travail"))}&body=${text}`}>
            {t("Par e-mail")}
          </a>
          {typeof navigator.share === "function" ? (
            <Button type="button" variant="secondary" onClick={() => void navigator.share({ text: message }).catch(() => undefined)}>
              <Icon name="share" size={18} /> {t("Autre application")}
            </Button>
          ) : null}
        </div>
        <Field label={t("Votre lien seul")}>
          <TextInput readOnly value={link} onFocus={(event) => event.target.select()} />
        </Field>
        <div>
          <CopyButton text={link} label={t("Copier le lien")} done={t("Lien copié")} />
        </div>
      </div>
    </Card>
  );
}

/** A candidate invites their friends, and sees who came. */
export function ReferralPage() {
  const queryClient = useQueryClient();
  const { data, error } = useReferrals();
  const [news, setNews] = useState(0);

  useEffect(() => {
    if (!data?.news) return;
    setNews(data.news);
    celebrate();
    queryClient.setQueryData<ReferralHome>(["referrals"], { ...data, news: 0 });
    void put("/me/referrals/seen", { count: data.count }).catch(() => undefined); // announced again next time
  }, [data, queryClient]);

  const title = t("Parrainer un ami");
  if (error) return <PageProblem title={title} error={error} />;
  if (!data) return <Loading />;
  return (
    <div className="page">
      <h1>{title}</h1>
      <p className="muted">{t("Chercher à plusieurs donne du courage. Envoyez votre lien : vous verrez ici qui est venu.")}</p>
      {news ? <Alert kind="success">{news > 1 ? t("{count} amis viennent de vous rejoindre. Merci !", { count: news }) : t("Un ami vient de vous rejoindre. Merci !")}</Alert> : null}
      <Badges count={data.count} />
      <Share home={data} />
      <Card title={t("Mes amis inscrits")} voice="friends">
        {data.friends.length ? (
          <ul className="referral-friends">
            {data.friends.map((friend, index) => (
              <li key={`${friend.created_at}-${index}`} style={{ animationDelay: `${Math.min(index, 8) * 70}ms` }}>
                <span className="referral-face" aria-hidden="true">
                  {friend.name.slice(0, 1).toUpperCase() || "?"}
                </span>
                <div>
                  <strong>{friend.name || t("Un ami")}</strong>
                  <p className="muted small">
                    {friend.confirmed ? t("inscription le {date}", { date: formatDate(friend.created_at, false) }) : t("doit encore confirmer son e-mail")}
                  </p>
                </div>
              </li>
            ))}
          </ul>
        ) : (
          <Empty picture="people" title={t("Personne n'est encore venu avec votre lien.")}>
            <p className="muted">{t("Pensez à un ami, à un collègue ou à quelqu'un de votre formation.")}</p>
          </Empty>
        )}
        <p className="muted small">{t("Vous voyez leur prénom et la date, rien de leur recherche. Ils ne voient rien de la vôtre. Aucune récompense en argent : juste un coup de main.")}</p>
      </Card>
    </div>
  );
}
