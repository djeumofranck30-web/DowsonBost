import { useQuery } from "@tanstack/react-query";
import { useLayoutEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { get, post } from "../api/client";
import { companyPath, usePostView, type CompanyNewsItem } from "../api/company";
import { schoolPath } from "../api/school";
import { t } from "../i18n";
import { formatDate } from "../lib/format";
import { useSeen } from "../lib/useSeen";
import { CompanyLogo, imageUrl } from "./OfferImage";
import { Card } from "./ui";

function NewsRow({ item }: { item: CompanyNewsItem }) {
  const [open, setOpen] = useState(false);
  const { company } = item;
  const row = useRef<HTMLElement>(null);
  usePostView(item.id, useSeen(row));
  // The button only comes when the two lines really cut the text.
  const text = useRef<HTMLParagraphElement>(null);
  const [cut, setCut] = useState(false);
  useLayoutEffect(() => {
    if (text.current) setCut(text.current.scrollHeight > text.current.clientHeight + 1);
  }, [item.body]);
  return (
    <article ref={row} className="news">
      {item.image ? <img className="post-picture" src={imageUrl(item.image)} alt="" loading="lazy" /> : null}
      <div>
        <p className="news-company">
          <CompanyLogo company={company} size={32} />
          <Link to={(company.kind === "school" ? schoolPath : companyPath)(company)} onClick={() => void post(`/company-posts/${item.id}/click`).catch(() => {})}>
            {company.name}
          </Link>
          <span className="muted small">{formatDate(item.created_at, false)}</span>
          {item.followed ? <span className="tag tag-flat">{t("Suivie")}</span> : null}
        </p>
        <h3>{item.title}</h3>
        <p ref={text} className={open ? "pre" : "pre post-excerpt"}>{item.body}</p>
        {cut ? (
          <button type="button" className="link-button" aria-expanded={open} aria-label={`${open ? t("Réduire") : t("Lire la suite")} : ${item.title}`} onClick={() => setOpen(!open)}>
            {open ? t("Réduire") : t("Lire la suite")}
          </button>
        ) : null}
      </div>
    </article>
  );
}

/** Home page of a candidate: nobody has to follow a company to read its news. */
export function CompanyNews() {
  const { data } = useQuery({ queryKey: ["company-news"], queryFn: () => get<{ news: CompanyNewsItem[] }>("/me/company-news") });
  if (!data?.news.length) return null;
  return (
    <Card title={t("Actualités des entreprises et des écoles")}>
      <div className="stack">
        {data.news.map((item) => (
          <NewsRow key={item.id} item={item} />
        ))}
      </div>
    </Card>
  );
}
