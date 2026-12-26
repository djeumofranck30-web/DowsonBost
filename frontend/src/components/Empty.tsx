import type { ReactNode } from "react";

/** Drawn on 200 × 140, over the sky and the steps shared by all the pictures. */
const PICTURES = {
  offers: (
    <>
      <path className="empty-line" d="M84 62v-8a6 6 0 0 1 6-6h20a6 6 0 0 1 6 6v8" />
      <rect className="empty-main" x="62" y="60" width="76" height="50" rx="8" />
      <path className="empty-shade" d="M62 80h76v6H62z" />
      <rect className="empty-sun" x="93" y="77" width="14" height="12" rx="3" />
    </>
  ),
  messages: (
    <>
      <path className="empty-paper" d="M92 66h50a9 9 0 0 1 9 9v20a9 9 0 0 1-9 9h-4v12l-13-12H92a9 9 0 0 1-9-9V75a9 9 0 0 1 9-9z" />
      <path className="empty-main" d="M56 34h56a9 9 0 0 1 9 9v24a9 9 0 0 1-9 9H76L62 89V76h-6a9 9 0 0 1-9-9V43a9 9 0 0 1 9-9z" />
      <g className="empty-sun">
        <circle cx="70" cy="55" r="4" />
        <circle cx="84" cy="55" r="4" />
        <circle cx="98" cy="55" r="4" />
      </g>
    </>
  ),
  applications: (
    <>
      <path className="empty-trail" d="M34 108c22 10 40 2 40-12s-18-14-18-2 22 14 38-6" />
      <path className="empty-main" d="M160 32 76 66l28 12z" />
      <path className="empty-shade" d="M160 32 104 78l4 26z" />
      <path className="empty-edge" d="M160 32 108 104l34-14z" />
    </>
  ),
  search: (
    <>
      <rect className="empty-paper" x="58" y="30" width="62" height="80" rx="7" />
      <path className="empty-line" d="M70 48h38M70 60h38M70 72h22" />
      <path className="empty-handle" d="m130 98 18 18" />
      <circle className="empty-glass" cx="114" cy="82" r="22" />
    </>
  ),
  people: (
    <>
      <rect className="empty-paper" x="98" y="40" width="54" height="68" rx="8" />
      <circle className="empty-edge" cx="125" cy="62" r="10" />
      <path className="empty-edge" d="M108 94a17 17 0 0 1 34 0z" />
      <rect className="empty-main" x="50" y="30" width="60" height="78" rx="8" />
      <circle className="empty-sun" cx="80" cy="56" r="12" />
      <path className="empty-sun" d="M60 94a20 20 0 0 1 40 0z" />
    </>
  ),
};

/** Shown where a list has nothing yet: a picture, what is missing and what to do about it. */
export function Empty({ picture, title, children }: { picture: keyof typeof PICTURES; title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <svg viewBox="0 0 200 140" width="200" height="140" aria-hidden="true">
        <circle className="empty-sky" cx="136" cy="52" r="44" />
        <path className="empty-steps" d="M20 140v-16h54v-10h54v-10h52v36z" />
        <g className="empty-object">{PICTURES[picture]}</g>
      </svg>
      <p className="empty-title">{title}</p>
      {children}
    </div>
  );
}
