import { useId } from "react";
import { getLanguage, t } from "../i18n";

const STAR = "M12 2.8l2.8 5.9 6.4.8-4.700 4.400 1.200 6.400L12 17.200l-5.700 3.100 1.200-6.400L2.800 9.500l6.400-.8z";
const FIVE = [1, 2, 3, 4, 5];

/** "4,3" in French, "4.3" in English. */
export const formatNote = (note: number) => note.toLocaleString(getLanguage(), { maximumFractionDigits: 1 });

/** A note out of five. The last star may be partly filled. */
export function Stars({ value, size = 20 }: { value: number; size?: number }) {
  return (
    <span className="stars" role="img" aria-label={t("{note} sur 5", { note: formatNote(value) })}>
      {FIVE.map((star) => (
        <svg key={star} viewBox="0 0 24 24" width={size} height={size} aria-hidden="true">
          <path d={STAR} className="star-empty" />
          <path d={STAR} className="star-full" style={{ clipPath: `inset(0 ${100 - Math.round(Math.min(1, Math.max(0, value - star + 1)) * 100)}% 0 0)` }} />
        </svg>
      ))}
    </span>
  );
}

/** Five stars to choose from, with the mouse, the finger or the arrows of the keyboard. */
export function StarInput({ label, value, onChange }: { label: string; value: number; onChange: (note: number) => void }) {
  const name = useId();
  return (
    <fieldset className="star-input">
      <legend>{label}</legend>
      <div className="row">
        {FIVE.map((star) => (
          <label key={star} className={star <= value ? "star-on" : undefined}>
            <input type="radio" name={name} required value={star} checked={value === star} onChange={() => onChange(star)} aria-label={t("{note} sur 5", { note: star })} />
            <svg viewBox="0 0 24 24" width={30} height={30} aria-hidden="true">
              <path d={STAR} />
            </svg>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
