import { t } from "../i18n";
import { deviceIsStill, setMotion, useMotion } from "../lib/motion";
import { Icon } from "./Icon";

/** Stops every animation of the site, or starts them again. Useless on a device that already asks for none. */
export function MotionButton({ inMenu = false }: { inMenu?: boolean }) {
  const on = useMotion();
  if (deviceIsStill()) return null;
  return (
    <button type="button" className={inMenu ? "nav-link nav-foot" : "link-button"} onClick={() => setMotion(!on)}>
      {inMenu ? <Icon name={on ? "pause" : "play"} /> : null}
      {on ? t("Couper les animations") : t("Remettre les animations")}
    </button>
  );
}
