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

export function Stats({ items }: { items: Stat[] }) {
  return (
    <div className="stats" data-voice="stats">
      {items.map((item) => (
        <StatTile key={item.label} {...item} />
      ))}
    </div>
  );
}
