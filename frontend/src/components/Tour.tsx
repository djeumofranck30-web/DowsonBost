import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { msg, t } from "../i18n";
import { Scene } from "./Scene";
import { Button } from "./ui";

interface Step {
  /** Address of the menu entry to light up; none for the welcome. */
  to?: string;
  title: string;
  text: string;
}

const CANDIDATE_STEPS: Step[] = [
  { title: msg("Bienvenue sur DowsonBost"), text: msg("Une minute pour voir où cliquer. Vous pouvez passer cette visite et la revoir plus tard.") },
  { to: "/analyse", title: msg("Commencez par votre CV"), text: msg("Importez-le ici. DowsonBost cherche les offres qui vous correspondent et les classe par score.") },
  { to: "/offres", title: msg("Des entreprises recrutent ici"), text: msg("Ces offres sont déposées directement sur DowsonBost. Vous postulez sans quitter le site.") },
  { to: "/candidatures", title: msg("Suivez vos candidatures"), text: msg("Voyez où en est chacune et lesquelles relancer.") },
  { to: "/alertes", title: msg("Laissez l'alerte chercher pour vous"), text: msg("Choisissez un rythme : vous recevez les nouvelles offres par e-mail.") },
  { to: "/profil", title: msg("Complétez votre profil"), text: msg("Plus il est précis, plus les scores sont justes. Vous y choisissez aussi si les entreprises peuvent vous voir.") },
  { to: "/support", title: msg("Besoin d'aide ?"), text: msg("Écrivez-nous ici. Vous pouvez aussi y revoir cette visite.") },
];

const COMPANY_STEPS: Step[] = [
  { title: msg("Bienvenue sur DowsonBost"), text: msg("Une minute pour voir où cliquer. Vous pouvez passer cette visite et la revoir plus tard.") },
  { to: "/", title: msg("Déposez vos offres"), text: msg("Créez une offre et fixez vos critères. Vous retrouvez ici les candidatures reçues.") },
  { to: "/candidats", title: msg("Trouvez des candidats"), text: msg("Cherchez parmi ceux qui ont accepté d'être visibles, puis invitez-les à postuler.") },
  { to: "/messages", title: msg("Échangez sur place"), text: msg("Vos conversations avec les candidats sont réunies ici.") },
  { to: "/profil", title: msg("Présentez votre entreprise"), text: msg("Ajoutez votre logo et une description : les candidats les voient à côté de vos offres.") },
  { to: "/support", title: msg("Besoin d'aide ?"), text: msg("Écrivez-nous ici. Vous pouvez aussi y revoir cette visite.") },
];

export const REPLAY = "dowsonbost:tour";
const seenKey = (userId: number) => `dowsonbost.tour.${userId}`;

export function replayTour(): void {
  window.dispatchEvent(new Event(REPLAY));
}

/** Opens by itself once for a `fresh` account, one that has done nothing yet; then on request. */
export function useTour(userId: number | undefined, fresh: boolean) {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (fresh && userId && !localStorage.getItem(seenKey(userId))) setOpen(true);
  }, [fresh, userId]);
  useEffect(() => {
    const replay = () => setOpen(true);
    window.addEventListener(REPLAY, replay);
    return () => window.removeEventListener(REPLAY, replay);
  }, []);
  function close() {
    if (userId) localStorage.setItem(seenKey(userId), "1");
    setOpen(false);
  }
  return { open, close };
}

const GAP = 16;
/** Same limit as in styles.css. */
export const isPhone = () => (typeof window.matchMedia === "function" ? window.matchMedia("(max-width: 47.5em)").matches : window.innerWidth <= 760);

interface Places {
  spot?: { left: number; top: number; width: number; height: number };
  card?: { left: number; top: number };
}

interface TourProps {
  company: boolean;
  /** Phones: the menu has to be unfolded to show its entries. */
  onMenu: (open: boolean) => void;
  onClose: () => void;
}

export function Tour({ company, onMenu, onClose }: TourProps) {
  const steps = company ? COMPANY_STEPS : CANDIDATE_STEPS;
  const [index, setIndex] = useState(0);
  const { to, title, text } = steps[index];
  const last = index === steps.length - 1;
  const dialog = useRef<HTMLDialogElement>(null);
  const card = useRef<HTMLDivElement>(null);
  const [places, setPlaces] = useState<Places>({});

  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    element?.querySelector<HTMLElement>(".btn-primary")?.focus();
    return () => element?.close();
  }, []);

  const showMenu = useRef(onMenu);
  showMenu.current = onMenu;
  useLayoutEffect(() => showMenu.current(Boolean(to)), [to]);
  useEffect(() => () => showMenu.current(false), []);

  useLayoutEffect(() => {
    const menu = document.querySelector(".sidebar nav");
    const target = to ? menu?.querySelector(`a[href="${to}"]`) : null;
    if (!target) {
      setPlaces({});
      return;
    }
    const measure = () => {
      target.scrollIntoView?.({ block: "nearest" });
      const { left, top, right, width, height } = target.getBoundingClientRect();
      const cardHeight = card.current?.offsetHeight ?? 0;
      const lowest = window.innerHeight - cardHeight - GAP;
      const phone = isPhone();
      setPlaces({
        spot: { left, top, width, height },
        card: phone
          ? { left: GAP, top: top + height + GAP > lowest ? Math.max(GAP, top - cardHeight - GAP) : lowest }
          : { left: right + 2 * GAP, top: Math.max(GAP, Math.min(top - GAP, lowest)) },
      });
    };
    measure();
    window.addEventListener("resize", measure);
    menu?.addEventListener("animationend", measure); // the menu slides while it unfolds
    const observer = typeof ResizeObserver === "function" ? new ResizeObserver(measure) : null; // it has just unfolded
    if (menu) observer?.observe(menu);
    return () => {
      window.removeEventListener("resize", measure);
      menu?.removeEventListener("animationend", measure);
      observer?.disconnect();
    };
  }, [to]);

  return (
    <dialog
      ref={dialog}
      className="tour"
      aria-labelledby="tour-title"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <div className={`tour-spot ${places.spot ? "" : "tour-spot-none"}`} style={places.spot} />
      <div className={`tour-card ${places.card ? "" : "tour-card-middle"}`} style={places.card} ref={card}>
        {to ? null : (
          <div className="tour-scene">
            <Scene />
          </div>
        )}
        <div className="tour-text" aria-live="polite">
          <p className="muted small">{t("Étape {step} sur {total}", { step: index + 1, total: steps.length })}</p>
          <h2 id="tour-title">{t(title)}</h2>
          <p>{t(text)}</p>
        </div>
        <div className="tour-actions">
          {last ? null : (
            <button type="button" className="link-button" onClick={onClose}>
              {t("Passer la visite")}
            </button>
          )}
          <div className="row">
            {index > 0 ? (
              <Button type="button" variant="secondary" onClick={() => setIndex(index - 1)}>
                {t("Retour")}
              </Button>
            ) : null}
            <Button type="button" onClick={() => (last ? onClose() : setIndex(index + 1))}>
              {last ? t("Terminer") : t("Suivant")}
            </Button>
          </div>
        </div>
      </div>
    </dialog>
  );
}
