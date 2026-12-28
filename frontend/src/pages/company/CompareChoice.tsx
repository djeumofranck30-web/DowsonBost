import { Button } from "../../components/ui";
import { t } from "../../i18n";

/** Same numbers on the server: LEAST and MOST in services/candidate_compare.py. */
export const LEAST_COMPARED = 2;
export const MOST_COMPARED = 4;

/** While candidates are ticked on the page of the offer. */
export function CompareChoice({ names, onCompare, onCancel }: { names: string[]; onCompare: () => void; onCancel: () => void }) {
  return (
    <div className="confirm stack reject-bar reject-choice">
      <p>{t("Cochez de 2 à {most} candidatures à comparer.", { most: MOST_COMPARED })}</p>
      <ul className="compare-chosen" aria-live="polite">
        {names.map((name, index) => (
          <li key={index} className="chip chip-on">
            {name}
          </li>
        ))}
      </ul>
      <div className="row">
        <Button type="button" disabled={names.length < LEAST_COMPARED} onClick={onCompare}>
          {t("Comparer ({count})", { count: names.length })}
        </Button>
        <Button type="button" variant="secondary" onClick={onCancel}>
          {t("Annuler")}
        </Button>
      </div>
    </div>
  );
}
