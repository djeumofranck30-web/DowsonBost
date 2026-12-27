import { useRef, useState } from "react";
import { usePostView, type CompanyPageData, type CompanyPost, type PageTexts } from "../api/company";
import { msg, t } from "../i18n";
import { formatDate } from "../lib/format";
import { useSeen } from "../lib/useSeen";
import { Icon } from "./Icon";
import { imageUrl } from "./OfferImage";
import { ReportButton } from "./ReportButton";
import { Button, Card } from "./ui";

/** Column of the company -> its title on the page. */
export const COMMITMENTS: Array<[Exclude<keyof PageTexts, "culture">, string]> = [
  ["commitment_social", msg("Responsabilité sociale")],
  ["commitment_environment", msg("Environnement")],
  ["commitment_diversity", msg("Diversité")],
  ["commitment_wellbeing", msg("Bien-être au travail")],
];

/** Nothing is asked of the video site before the click: it may leave cookies. */
export function CompanyVideo({ video, name }: { video: NonNullable<CompanyPageData["company"]["video"]>; name: string }) {
  const [playing, setPlaying] = useState(false);
  return (
    <Card title={t("En vidéo")}>
      <div className="company-video">
        {playing ? (
          <iframe
            src={video.player}
            title={t("Vidéo de {name}", { name })}
            allow="autoplay; encrypted-media; fullscreen; picture-in-picture"
            allowFullScreen
            referrerPolicy="strict-origin-when-cross-origin"
          />
        ) : (
          <button type="button" onClick={() => setPlaying(true)}>
            <Icon name="play" size={44} />
            <span>{t("Lire la vidéo")}</span>
            <small>{t("Elle vient de {provider}, qui peut déposer des cookies.", { provider: video.provider })}</small>
          </button>
        )}
      </div>
    </Card>
  );
}

export function Commitments({ company }: { company: PageTexts }) {
  const filled = COMMITMENTS.filter(([key]) => company[key]);
  if (!filled.length) return null;
  return (
    <Card title={t("Nos engagements")}>
      <div className="showcase-grid">
        {filled.map(([key, title]) => (
          <div key={key}>
            <h3>{t(title)}</h3>
            <p className="pre">{company[key]}</p>
          </div>
        ))}
      </div>
    </Card>
  );
}

const Picture = ({ post }: { post: CompanyPost }) =>
  post.image ? <img className="post-picture" src={imageUrl(post.image)} alt="" loading="lazy" /> : null;

interface PostsProps {
  posts: CompanyPost[];
  canReport: boolean;
}

export function JobSheets({ posts, canReport }: PostsProps) {
  if (!posts.length) return null;
  return (
    <Card title={t("Nos métiers")}>
      <div className="showcase-grid">
        {posts.map((post) => (
          <article key={post.id}>
            <Picture post={post} />
            <h3>{post.title}</h3>
            <p className="pre">{post.body}</p>
            {post.detail ? (
              <p className="pre">
                <strong>{t("Et ensuite :")}</strong> {post.detail}
              </p>
            ) : null}
            {canReport ? <ReportButton kind="post" id={post.id} /> : null}
          </article>
        ))}
      </div>
    </Card>
  );
}

export function Testimonials({ posts, canReport }: PostsProps) {
  if (!posts.length) return null;
  return (
    <Card title={t("Ils y travaillent")}>
      <div className="showcase-grid">
        {posts.map((post) => (
          <figure key={post.id} className="testimonial">
            <blockquote className="pre">{post.body}</blockquote>
            <figcaption>
              {post.image ? <img src={imageUrl(post.image)} alt="" loading="lazy" /> : null}
              <span>
                <strong>{post.title}</strong>
                {post.detail ? <span className="muted small">{post.detail}</span> : null}
              </span>
            </figcaption>
            {canReport ? <ReportButton kind="post" id={post.id} /> : null}
          </figure>
        ))}
      </div>
    </Card>
  );
}

function NewsArticle({ post, canReport }: { post: CompanyPost; canReport: boolean }) {
  const article = useRef<HTMLElement>(null);
  usePostView(post.id, useSeen(article));
  return (
    <article ref={article} className="news">
      <Picture post={post} />
      <div>
        <h3>{post.title}</h3>
        <p className="muted small">{formatDate(post.created_at, false)}</p>
        <p className="pre">{post.body}</p>
        {canReport ? <ReportButton kind="post" id={post.id} /> : null}
      </div>
    </article>
  );
}

const FIRST_NEWS = 3;

export function News({ posts, canReport }: PostsProps) {
  const [all, setAll] = useState(false);
  if (!posts.length) return null;
  return (
    <Card title={t("Actualités")}>
      <div className="stack">
        {(all ? posts : posts.slice(0, FIRST_NEWS)).map((post) => (
          <NewsArticle key={post.id} post={post} canReport={canReport} />
        ))}
        {!all && posts.length > FIRST_NEWS ? (
          <div>
            <Button type="button" variant="secondary" onClick={() => setAll(true)}>
              {t("Voir toutes les actualités ({count})", { count: posts.length })}
            </Button>
          </div>
        ) : null}
      </div>
    </Card>
  );
}
