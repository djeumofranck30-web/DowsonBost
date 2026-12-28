import { t } from "../i18n";
import { changeTheme, useTheme } from "../lib/theme";
import { Icon } from "./Icon";

/** Switches between light and dark. In the menu, its name is written next to the icon. */
export function ThemeButton({ inMenu = false }: { inMenu?: boolean }) {
  const dark = useTheme() === "dark";
  const label = dark ? t("Mode clair") : t("Mode sombre");
  return (
    <button
      type="button"
      className={inMenu ? "nav-link nav-foot" : "theme-button"}
      aria-label={inMenu ? undefined : label}
      title={inMenu ? undefined : label}
      onClick={(event) => changeTheme(dark ? "light" : "dark", event.currentTarget)}
    >
      <Icon name={dark ? "sun" : "moon"} />
      {inMenu ? label : null}
    </button>
  );
}
