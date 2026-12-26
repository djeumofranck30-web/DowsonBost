import { t } from "../i18n";
import { useCountUp } from "../lib/motion";
import { Icon, type IconName } from "./Icon";

export interface Stat {
  icon: IconName;
  value: number;
  label: string;
  /** "{value} %" for instance. */
  format?: (value: number) => string;
}

function StatTile({ icon, value, label, format = String }: Stat) {
  const shown = useCountUp(value);
  return (
    <div className="stat">
      <Icon name={icon} />
      <span className="stat-value">{format(shown)}</span>
      <span className="stat-label">{label}</span>
    </div>
  );
}

/** Share of the views that gave an application. A dash stands for what cannot be told yet. */
export function viewRate(applications: number, views: number): Stat {
  // Applications sent before the views were counted would give more than 100 %.
  const rate = views ? Math.min(100, (applications / views) * 100) : 0;
  return {
    icon: "trend",
    value: Math.round(rate),
    label: t("des vues donnent une candidature"),
    format: (n) => (views ? (rate > 0 && rate < 1 ? "< 1 %" : `${n} %`) : "–"),
  };
}

export function Stats({ items }: { items: Stat[] }) {
  return (
    <div className="stats" data-voice="stats">
      {items.map((item) => (
        <StatTile key={item.label} {...item} />
      ))}
    </div>
  );
}
