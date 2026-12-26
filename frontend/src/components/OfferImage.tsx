import { useState } from "react";
import { API_BASE } from "../api/client";
import { t } from "../i18n";

/** Address of a logo or of the picture of an offer. */
export const imageUrl = (token: string) => `${API_BASE}/company-images/${token}`;

/** Logo of a company, or its first letters. Always next to its name. */
export function CompanyLogo({ company, size = 56 }: { company: { name: string; logo?: string }; size?: number }) {
  const style = { width: size, height: size, fontSize: size * 0.36 };
  if (company.logo) return <img className="company-logo" src={imageUrl(company.logo)} alt="" style={style} />;
  const initials = company.name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((word) => word[0].toUpperCase())
    .join("");
  return (
    <span className="company-logo" style={style} aria-hidden="true">
      {initials}
    </span>
  );
}

const TONES = ["blue", "sun", "night"];

/** Rising steps in the colours of DowsonBost, for the offers and the pages without a picture. */
export function DefaultPicture({ id }: { id: number }) {
  return (
    <svg className={`offer-default offer-default-${TONES[id % TONES.length]}`} viewBox="0 0 680 120" preserveAspectRatio="xMaxYMax slice" aria-hidden="true">
      <circle cx="566" cy="46" r="30" />
      {[0, 1, 2, 3, 4].map((step) => (
        <rect key={step} x={430 + step * 50} y={102 - step * 17} width="51" height="120" />
      ))}
    </svg>
  );
}

interface BannerProps {
  offer: { id?: number; title: string; image?: string };
  company: { name: string; logo?: string };
  /** Taller, with nothing cut. */
  whole?: boolean;
}

/** Top of an offer: its picture, with the logo of the company. */
export function OfferBanner({ offer, company, whole = false }: BannerProps) {
  // A poster cut in its middle cannot be read: it is shown whole, on a blurred copy of itself.
  const [poster, setPoster] = useState(false);
  return (
    <div className={`offer-banner ${whole && offer.image ? "offer-banner-whole" : ""}`}>
      {offer.image ? (
        <div className={`offer-frame ${poster ? "offer-frame-poster" : ""}`}>
          {poster ? <img className="offer-backdrop" src={imageUrl(offer.image)} alt="" /> : null}
          <img
            className="offer-picture"
            src={imageUrl(offer.image)}
            alt={t("Image de l'offre {title}", { title: offer.title })}
            loading="lazy"
            onLoad={({ currentTarget: { naturalHeight, naturalWidth } }) => setPoster(naturalHeight > naturalWidth)}
          />
        </div>
      ) : (
        <DefaultPicture id={offer.id ?? 0} />
      )}
      <CompanyLogo company={company} />
    </div>
  );
}
