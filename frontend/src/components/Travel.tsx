import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { del, get, put } from "../api/client";
import type { Travel } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { msg, t } from "../i18n";
import { Collapse } from "./Collapse";
import { Icon, type IconName } from "./Icon";
import { useFormOptions } from "./SearchFields";
import { Alert, Button, Field, Select, TextInput } from "./ui";

export interface Home {
  city: string;
  postal_code: string;
  country: string;
  mode: Travel["mode"];
}

const MODES: Record<Travel["mode"], { icon: IconName; label: string; short: string }> = {
  car: { icon: "car", label: msg("En voiture"), short: msg("en voiture") },
  transit: { icon: "train", label: msg("En transports"), short: msg("en transports") },
  bike: { icon: "bike", label: msg("À vélo"), short: msg("à vélo") },
  walk: { icon: "walk", label: msg("À pied"), short: msg("à pied") },
};
const LIMITS = [15, 30, 45, 60, 90];

export const useHome = (enabled = true) =>
  useQuery({ queryKey: ["travel"], queryFn: () => get<{ home: Home | null }>("/me/travel"), staleTime: Infinity, enabled });

/** « 1 h 15 » */
export function duration(minutes: number): string {
  if (minutes < 60) return t("{count} min", { count: minutes });
  const rest = minutes % 60;
  return rest ? t("{hours} h {minutes}", { hours: Math.floor(minutes / 60), minutes: String(rest).padStart(2, "0") }) : t("{hours} h", { hours: minutes / 60 });
}

/** Estimated time from home to the offer. A click opens the exact route, on a map site. */
export function TravelTag({ travel, place }: { travel?: Travel | null; place: string }) {
  if (!travel) return null;
  const mode = MODES[travel.mode];
  const text = travel.same_city
    ? t("Dans votre ville")
    : travel.minutes === null
      ? t("à {km} km de chez vous", { km: travel.km })
      : t("environ {time} {mode}", { time: duration(travel.minutes), mode: t(mode.short) });
  return (
    <a
      className={`tag tag-flat travel ${travel.minutes !== null && travel.minutes <= 30 ? "travel-near" : ""}`}
      href={`https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(place)}`}
      target="_blank"
      rel="noopener noreferrer"
      title={t("Estimation depuis le centre de votre ville. Cliquez pour l'itinéraire exact.")}
      aria-label={t("{time}. Itinéraire exact vers {place} (nouvel onglet)", { time: text, place })}
    >
      <Icon name={travel.same_city ? "home" : mode.icon} size={16} />
      {text}
    </a>
  );
}

function HomeForm({ home, onDone }: { home: Home | null; onDone: () => void }) {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const countries = useFormOptions().data?.countries ?? ["France"];
  const [value, setValue] = useState<Home>(
    home ?? { city: user?.home_city ?? "", postal_code: user?.postal_code ?? "", country: user?.country || "France", mode: "car" },
  );
  const refresh = (saved: { home: Home | null }) => {
    queryClient.setQueryData(["travel"], saved);
    for (const key of [["offer-search"], ["company-offers"], ["analysis-results"]]) queryClient.invalidateQueries({ queryKey: key });
    onDone();
  };
  const save = useMutation({ mutationFn: () => put<{ home: Home }>("/me/travel", value), onSuccess: refresh });
  const forget = useMutation({ mutationFn: () => del<{ home: null }>("/me/travel"), onSuccess: refresh });
  const problem = save.error ?? forget.error;
  // Not a form: it is inside the one of the search.
  const send = () => value.city.trim() && save.mutate();
  const enter = (event: { key: string; preventDefault: () => void }) => {
    if (event.key !== "Enter") return;
    event.preventDefault();
    send();
  };
  return (
    <div className="travel-form stack" role="group" aria-label={t("Mon point de départ")}>
      <div className="grid-3">
        <Field label={t("Votre ville")}>
          <TextInput autoComplete="address-level2" maxLength={100} value={value.city} onKeyDown={enter} onChange={(e) => setValue({ ...value, city: e.target.value })} />
        </Field>
        <Field label={t("Code postal")}>
          <TextInput autoComplete="postal-code" maxLength={12} value={value.postal_code} onKeyDown={enter} onChange={(e) => setValue({ ...value, postal_code: e.target.value })} />
        </Field>
        <Field label={t("Pays")}>
          <Select value={value.country} onChange={(e) => setValue({ ...value, country: e.target.value })}>
            {[...new Set([value.country, ...countries])].map((country) => (
              <option key={country} value={country}>
                {t(country)}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <Field label={t("Comment vous déplacez-vous ?")} group>
        <div className="chips">
          {Object.entries(MODES).map(([mode, { icon, label }]) => (
            <button
              type="button"
              key={mode}
              className={`chip chip-icon ${value.mode === mode ? "chip-on" : ""}`}
              aria-pressed={value.mode === mode}
              onClick={() => setValue({ ...value, mode: mode as Travel["mode"] })}
            >
              <Icon name={icon} size={18} />
              {t(label)}
            </button>
          ))}
        </div>
      </Field>
      <p className="muted small">{t("Seulement votre ville, jamais votre adresse. Les entreprises ne la voient pas, et votre zone de recherche ne change pas.")}</p>
      <Alert>{problem instanceof Error ? problem.message : ""}</Alert>
      <div className="row">
        <Button type="button" busy={save.isPending} disabled={!value.city.trim()} onClick={send}>
          {t("Calculer mes trajets")}
        </Button>
        {home ? (
          <button type="button" className="link-button" disabled={forget.isPending} onClick={() => forget.mutate()}>
            {t("Ne plus calculer")}
          </button>
        ) : null}
      </div>
    </div>
  );
}

/** Where the candidate leaves from, then the longest journey they accept. */
export function TravelFilter({ value, onChange }: { value: number; onChange: (minutes: number) => void }) {
  const { data } = useHome();
  const [editing, setEditing] = useState(false);
  if (!data) return null;
  const { home } = data;
  return (
    <div className="travel-filter">
      {home ? (
        <Field label={t("Trajet depuis {city}, {mode}", { city: home.city, mode: t(MODES[home.mode].short) })} group>
          <div className="chips">
            {LIMITS.map((limit) => (
              <button
                type="button"
                key={limit}
                className={`chip ${value === limit ? "chip-on" : ""}`}
                aria-pressed={value === limit}
                aria-label={t("{time} au maximum", { time: duration(limit) })}
                onClick={() => onChange(value === limit ? 0 : limit)}
              >
                {duration(limit)}
              </button>
            ))}
            <button type="button" className="link-button" aria-expanded={editing} onClick={() => setEditing(!editing)}>
              {t("Modifier")}
            </button>
          </div>
        </Field>
      ) : (
        <button type="button" className="btn btn-secondary btn-small my-search" aria-expanded={editing} onClick={() => setEditing(!editing)}>
          <Icon name="car" size={18} />
          {t("Afficher le temps de trajet depuis chez moi")}
        </button>
      )}
      <Collapse open={editing}>
        <HomeForm key={home?.city ?? ""} home={home} onDone={() => { setEditing(false); if (value) onChange(0); }} />
      </Collapse>
      {home && value ? <p className="muted small">{t("Temps estimés, sans les bouchons. Les offres en télétravail restent affichées, celles sans ville précise sont masquées.")}</p> : null}
    </div>
  );
}
