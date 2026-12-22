import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { get, api } from "../api/client";
import type { AnalysisOptions, ApplyReadiness, NotificationSettings } from "../api/types";
import { Alert, Button, Card, Checkbox, Field, Select, TextInput } from "../components/ui";
import { formatDate } from "../lib/format";
import { localToUtcHour, utcToLocalHour } from "../lib/time";

const WEEKDAYS: Array<[string, string]> = [
  ["daily", "Tous les jours"],
  ["monday", "Lundi"],
  ["tuesday", "Mardi"],
  ["wednesday", "Mercredi"],
  ["thursday", "Jeudi"],
  ["friday", "Vendredi"],
  ["saturday", "Samedi"],
  ["sunday", "Dimanche"],
];

const FREQUENCIES: Array<[string, string]> = [
  ["after_search", "Après chaque analyse"],
  ["daily", "Une fois par jour"],
  ["weekly", "Une fois par semaine"],
];

const WATCH_INTERVALS: Array<[number, string]> = [
  [24, "Une fois par jour"],
  [12, "Toutes les 12 heures"],
  [6, "Toutes les 6 heures"],
];

const NO_EMAIL = "L'envoi d'e-mails n'est pas configuré sur le serveur : aucun e-mail ne partira.";

export function AlertsPage() {
  const queryClient = useQueryClient();
  const settings = useQuery({
    queryKey: ["notifications"],
    queryFn: () => get<NotificationSettings>("/me/notifications"),
  });
  const analysis = useQuery({ queryKey: ["meta", "analysis"], queryFn: () => get<AnalysisOptions>("/meta/analysis") });
  const readiness = useQuery({ queryKey: ["apply", "readiness"], queryFn: () => get<ApplyReadiness>("/apply/readiness") });
  const noEmail = readiness.data?.email === false;
  const [form, setForm] = useState<NotificationSettings | null>(null);

  useEffect(() => {
    if (settings.data && !form) setForm(settings.data);
  }, [settings.data, form]);

  const save = useMutation({
    mutationFn: (value: NotificationSettings) => api<NotificationSettings>("PUT", "/me/notifications", value),
    onSuccess: (saved) => {
      setForm(saved);
      queryClient.setQueryData(["notifications"], saved);
    },
  });

  if (settings.isLoading || !form) return <p className="muted">Chargement…</p>;
  if (settings.error) return <Alert>{(settings.error as Error).message}</Alert>;

  const set = <K extends keyof NotificationSettings>(key: K, value: NotificationSettings[K]) =>
    setForm({ ...form, [key]: value });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (form) save.mutate(form);
  }

  const localHour = utcToLocalHour(form.auto_search_hour);

  return (
    <div className="page">
      <h1>Alertes et recherche automatique</h1>
      <form className="stack" onSubmit={onSubmit}>
        <Card title="Alerte nouvelles offres">
          <div className="stack">
            <p className="muted small">
              DowsonBost cherche les offres récentes, note seulement celles que vous n'avez jamais vues et vous écrit si
              l'une d'elles atteint votre score. Il faut au moins une analyse déjà faite.
            </p>
            <Checkbox
              label="M'alerter quand une nouvelle offre atteint mon score"
              checked={form.watch_enabled}
              onChange={(e) => set("watch_enabled", e.target.checked)}
            />
            {form.watch_enabled ? (
              <>
                <div className="grid-2">
                  <Field label={`Score à atteindre : ${form.watch_min_score}`}>
                    <input
                      type="range"
                      min={0}
                      max={100}
                      step={5}
                      value={form.watch_min_score}
                      onChange={(e) => set("watch_min_score", Number(e.target.value))}
                    />
                  </Field>
                  <Field label="Vérifier">
                    <Select
                      value={form.watch_interval_hours}
                      onChange={(e) => set("watch_interval_hours", Number(e.target.value))}
                    >
                      {WATCH_INTERVALS.map(([value, label]) => (
                        <option key={value} value={value}>
                          {label}
                        </option>
                      ))}
                    </Select>
                  </Field>
                </div>
                {noEmail ? <Alert>{NO_EMAIL}</Alert> : null}
                {form.next_watch_at ? (
                  <p className="muted small">Prochaine vérification : à partir du {formatDate(form.next_watch_at)}</p>
                ) : null}
              </>
            ) : null}
          </div>
        </Card>

        <Card title="Résumé des analyses par e-mail">
          <div className="stack">
            <Checkbox
              label="M'envoyer par e-mail les meilleures offres de mes analyses"
              checked={form.email_alerts_enabled}
              onChange={(e) => set("email_alerts_enabled", e.target.checked)}
            />
            {form.email_alerts_enabled ? (
              <div className="grid-2">
                <Field label={`Score minimum : ${form.alert_min_score}`}>
                  <input
                    type="range"
                    min={0}
                    max={100}
                    step={5}
                    value={form.alert_min_score}
                    onChange={(e) => set("alert_min_score", Number(e.target.value))}
                  />
                </Field>
                <Field label="Fréquence">
                  <Select value={form.alert_frequency} onChange={(e) => set("alert_frequency", e.target.value)}>
                    {FREQUENCIES.map(([value, label]) => (
                      <option key={value} value={value}>
                        {label}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field label="Nombre d'offres par e-mail" hint="Entre 1 et 50, les mieux notées d'abord">
                  <TextInput
                    type="number"
                    min={1}
                    max={50}
                    value={form.auto_search_daily_limit}
                    onChange={(e) => set("auto_search_daily_limit", Number(e.target.value))}
                  />
                </Field>
              </div>
            ) : null}
            {form.email_alerts_enabled && noEmail ? <Alert>{NO_EMAIL}</Alert> : null}
          </div>
        </Card>

        <Card title="Recherche automatique">
          <div className="stack">
            <p className="muted small">
              DowsonBost relance l'analyse avec votre CV actuel, puis envoie le résumé ci-dessus s'il est activé. Il ne postule jamais tout seul
              sur Indeed ou LinkedIn. Il faut au moins une analyse déjà faite.
            </p>
            <Checkbox
              label="Activer la recherche automatique"
              checked={form.auto_search_enabled}
              onChange={(e) => set("auto_search_enabled", e.target.checked)}
            />
            {form.auto_search_enabled ? (
              <>
                <div className="grid-2">
                  <Field label="Jour">
                    <Select value={form.auto_search_weekday} onChange={(e) => set("auto_search_weekday", e.target.value)}>
                      {WEEKDAYS.map(([value, label]) => (
                        <option key={value} value={value}>
                          {label}
                        </option>
                      ))}
                    </Select>
                  </Field>
                  <Field label="Heure (heure locale)">
                    <Select
                      value={localHour}
                      onChange={(e) => set("auto_search_hour", localToUtcHour(Number(e.target.value)))}
                    >
                      {Array.from({ length: 24 }, (_, h) => (
                        <option key={h} value={h}>
                          {String(h).padStart(2, "0")} h
                        </option>
                      ))}
                    </Select>
                  </Field>
                  <Field label="Moteurs">
                    <Select value={form.auto_search_provider} onChange={(e) => set("auto_search_provider", e.target.value)}>
                      {(analysis.data?.providers ?? [{ value: form.auto_search_provider, label: form.auto_search_provider }]).map(
                        (p) => (
                          <option key={p.value} value={p.value}>
                            {p.label}
                          </option>
                        ),
                      )}
                    </Select>
                  </Field>
                  <Field label="Profondeur">
                    <Select value={form.auto_search_depth} onChange={(e) => set("auto_search_depth", e.target.value)}>
                      {(analysis.data?.depths ?? []).map((d) => (
                        <option key={d.value} value={d.value}>
                          {d.label}
                        </option>
                      ))}
                    </Select>
                  </Field>
                </div>
                {form.next_auto_search_at ? (
                  <p className="muted small">Prochaine recherche : {formatDate(form.next_auto_search_at)}</p>
                ) : null}
              </>
            ) : null}
          </div>
        </Card>

        <Card title="Relances">
          <Checkbox
            label="Me rappeler par e-mail les candidatures sans réponse depuis 7 jours"
            checked={form.followup_emails_enabled}
            onChange={(e) => set("followup_emails_enabled", e.target.checked)}
          />
          {form.followup_emails_enabled && noEmail ? <Alert>{NO_EMAIL}</Alert> : null}
        </Card>

        <Alert>{save.error instanceof Error ? save.error.message : ""}</Alert>
        <Alert kind="success">{save.isSuccess ? "Préférences enregistrées." : ""}</Alert>
        <div>
          <Button type="submit" busy={save.isPending}>
            Enregistrer
          </Button>
        </div>
      </form>
    </div>
  );
}
