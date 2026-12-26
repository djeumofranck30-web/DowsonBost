import { useEffect, useRef, useState } from "react";
import { t } from "../i18n";
import { imageUrl } from "./OfferImage";
import { Button } from "./ui";

/** Share menu of the phone, or copy of the address on a computer. */
export function ShareButton({ path, title }: { path: string; title: string }) {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 2500);
    return () => clearTimeout(timer);
  }, [copied]);

  async function share() {
    const url = `${window.location.origin}${path}`;
    try {
      if (typeof navigator.share === "function") await navigator.share({ title, url });
      else {
        await navigator.clipboard.writeText(url);
        setCopied(true);
      }
    } catch {
      // Share menu closed, or copy refused by the browser: the address is still in its bar.
    }
  }
  return (
    <Button type="button" variant="secondary" onClick={() => void share()}>
      <span aria-live="polite">{copied ? t("Lien copié") : t("Partager la page")}</span>
    </Button>
  );
}

const columns = (count: number) => (count <= 4 ? count : count <= 6 ? 3 : 4);

/** Photos of a company. A click opens them one by one on the whole screen. */
export function PhotoGallery({ photos }: { photos: string[] }) {
  const viewer = useRef<HTMLDialogElement>(null);
  const [shown, setShown] = useState<number | null>(null);
  const open = shown !== null;
  useEffect(() => {
    if (open) viewer.current?.showModal?.();
  }, [open]);
  const move = (step: number) => setShown((index) => (index === null ? null : (index + step + photos.length) % photos.length));

  return (
    <>
      <div className={`photos photos-${photos.length}`} style={{ "--columns": columns(photos.length) } as React.CSSProperties}>
        {photos.map((token, index) => (
          <button key={token} type="button" className="photo" aria-label={t("Agrandir la photo {number}", { number: index + 1 })} onClick={() => setShown(index)}>
            <img src={imageUrl(token)} alt="" loading="lazy" />
          </button>
        ))}
      </div>
      {shown !== null ? (
        <dialog
          ref={viewer}
          className="viewer"
          aria-label={t("Photos")}
          onClose={() => setShown(null)}
          onKeyDown={(event) => {
            if (event.key === "ArrowRight") move(1);
            if (event.key === "ArrowLeft") move(-1);
          }}
        >
          <img key={shown} src={imageUrl(photos[shown])} alt={t("Photo {number}", { number: shown + 1 })} />
          <div className="viewer-bar">
            {photos.length > 1 ? (
              <>
                <Button type="button" variant="secondary" onClick={() => move(-1)}>
                  {t("Précédente")}
                </Button>
                <span>
                  {shown + 1} / {photos.length}
                </span>
                <Button type="button" variant="secondary" onClick={() => move(1)}>
                  {t("Suivante")}
                </Button>
              </>
            ) : null}
            <Button type="button" variant="secondary" onClick={() => setShown(null)}>
              {t("Fermer")}
            </Button>
          </div>
        </dialog>
      ) : null}
    </>
  );
}
