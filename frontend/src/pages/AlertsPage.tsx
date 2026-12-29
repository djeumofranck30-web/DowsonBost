import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { get, api } from "../api/client";
import type { AnalysisOptions, ApplyReadiness, NotificationSettings } from "../api/types";
import { Alert, Button, Card, Checkbox, Field, Loading, Select, TextInput } from "../components/ui";
import { PhoneCard } from "../components/PhoneCard";
import { FollowedCompanies } from "../components/FollowCompany";
import { formatDate } from "../lib/format";
import { localToUtcHour, utcToLocalHour } from "../lib/time";
import { msg, t } from "../i18n";

const WEEKDAYS: Array<[string, string]> = [
  ["daily", msg("Tous les jours")],
  ["monday", msg("Lundi")],
  ["tuesday", msg("Mardi")],
  ["wednesday", msg("Mercredi")],
  ["thursday", msg("Jeudi")],
  ["friday", msg("Vendredi")],
  ["saturday", msg("Samedi")],
  ["sunday", msg("Dimanche")],
];

const FREQUENCIES: Array<[string, string]> = [
  ["after_search", msg("Après chaque analyse")],
  ["daily", msg("Une fois par jour")],
  ["weekly", msg("Une fois par semaine")],
];

const WATCH_INTERVALS: Array<[number, string]> = [
  [24, msg("Une fois par jour")],
  [12, msg("Toutes les 12 heures")],
  [6, msg("Toutes les 6 heures")],
];

const NO_EMAIL = msg("L'envoi d'e-mails n'est pas configuré sur le serveur : aucun e-mail ne partira.");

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
      queryClient.invalidateQueries({ queryKey: ["company-offers"] });
      queryClient.invalidateQueries({ queryKey: ["today"] });
    },
  });

  if (settings.isLoading || !form) return <Loading />;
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
      <h1>{t("Alertes et recherche automatique")}</h1>
      <p className="muted">{t("Les alertes et la recherche automatique s'appuient sur votre dernière analyse. Sans analyse, elles ne trouvent rien.")}</p>
      <PhoneCard />
      <form className="stack" onSubmit={onSubmit}>
        <Card title={t("Alerte nouvelles offres")} voice="watch">
          <div className="stack">
            <p className="muted small">
              {t("Un e-mail dès qu'une offre récente, jamais vue, atteint votre score.")}
            </p>
            <Checkbox
              label={t("M'alerter quand une nouvelle offre atteint mon score")}
              checked={form.watch_enabled}
              onChange={(e) => set("watch_enabled", e.target.checked)}
            />
            {form.watch_enabled ? (
              <>
                <div className="grid-2">
                  <Field label={t("Score à atteindre : {score}", { score: form.watch_min_score })}>
                    <input
                      type="range"
                      min={0}
                      max={100}
                      step={5}
                      value={form.watch_min_score}
                      onChange={(e) => set("watch_min_score", Number(e.target.value))}
                    />
                  </Field>
                  <Field label={t("Vérifier")}>
                    <Select
                      value={form.watch_interval_hours}
                      onChange={(e) => set("watch_interval_hours", Number(e.target.value))}
                    >
                      {WATCH_INTERVALS.map(([value, label]) => (
                        <option key={value} value={value}>
                          {t(label)}
                        </option>
                      ))}
                    </Select>
                  </Field>
                </div>
                {noEmail ? <Alert>{t(NO_EMAIL)}</Alert> : null}
                {form.next_watch_at ? (
                  <p className="muted small">{t("Prochaine vérification : à partir du {date}", { date: formatDate(form.next_watch_at) })}</p>
                ) : null}
              </>
            ) : null}
          </div>
        </Card>

        <Card title={t("Offres des entreprises")} voice="alert">
          <div className="stack">
            <Checkbox
              label={t("M'envoyer un e-mail quand une entreprise dépose une offre qui me correspond")}
              checked={form.company_offers_enabled}
              onChange={(e) => set("company_offers_enabled", e.target.checked)}
            />
            <p className="muted small">{t("Un e-mail par jour au maximum, et jamais deux fois la même offre.")}</p>
            {form.company_offers_enabled && noEmail ? <Alert>{t(NO_EMAIL)}</Alert> : null}
          </div>
        </Card>

        <FollowedCompanies />

        <Card title={t("Résumé des analyses par e-mail")}>
          <div className="stack">
            <Checkbox
              label={t("M'envoyer par e-mail les meilleures offres de mes analyses")}
              checked={form.email_alerts_enabled}
              onChange={(e) => set("email_alerts_enabled", e.target.checked)}
            />
            {form.email_alerts_enabled ? (
              <div className="grid-2">
                <Field label={t("Score minimum : {score}", { score: form.alert_min_score })}>
                  <input
                    type="range"
                    min={0}
                    max={100}
                    step={5}
                    value={form.alert_min_score}
                    onChange={(e) => set("alert_min_score", Number(e.target.value))}
                  />
                </Field>
                <Field label={t("Fréquence")}>
                  <Select value={form.alert_frequency} onChange={(e) => set("alert_frequency", e.target.value)}>
                    {FREQUENCIES.map(([value, label]) => (
                      <option key={value} value={value}>
                        {t(label)}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field label={t("Nombre d'offres par e-mail")} hint={t("Entre 1 et 50, les mieux notées d'abord")}>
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
            {form.email_alerts_enabled && noEmail ? <Alert>{t(NO_EMAIL)}</Alert> : null}
          </div>
        </Card>

        <Card title={t("Recherche automatique")} voice="auto-search">
          <div className="stack">
            <p className="muted small">
              {t("L'analyse repart toute seule avec votre CV actuel. Aucune candidature n'est envoyée sans vous.")}
            </p>
            <Checkbox
              label={t("Activer la recherche automatique")}
              checked={form.auto_search_enabled}
              onChange={(e) => set("auto_search_enabled", e.target.checked)}
            />
            {form.auto_search_enabled ? (
              <>
                <div className="grid-2">
                  <Field label={t("Jour")}>
                    <Select value={form.auto_search_weekday} onChange={(e) => set("auto_search_weekday", e.target.value)}>
                      {WEEKDAYS.map(([value, label]) => (
                        <option key={value} value={value}>
                          {t(label)}
                        </option>
                      ))}
                    </Select>
                  </Field>
                  <Field label={t("Heure (heure locale)")}>
                    <Select
                      value={localHour}
                      onChange={(e) => set("auto_search_hour", localToUtcHour(Number(e.target.value)))}
                    >
                      {Array.from({ length: 24 }, (_, h) => (
                        <option key={h} value={h}>
                          {t("{hour} h", { hour: String(h).padStart(2, "0") })}
                        </option>
                      ))}
                    </Select>
                  </Field>
                  <Field label={t("Moteurs")}>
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
                  <Field label={t("Profondeur")}>
                    <Select
                      // A kind of analysis closed for now: the search uses this one meanwhile.
                      value={
                        analysis.data?.depths.some((d) => d.value === form.auto_search_depth)
                          ? form.auto_search_depth
                          : analysis.data?.default_depth
                      }
                      onChange={(e) => set("auto_search_depth", e.target.value)}
                    >
                      {(analysis.data?.depths ?? []).map((d) => (
                        <option key={d.value} value={d.value}>
                          {d.label}
                        </option>
                      ))}
                    </Select>
                  </Field>
                </div>
                {form.next_auto_search_at ? (
                  <p className="muted small">{t("Prochaine recherche : {date}", { date: formatDate(form.next_auto_search_at) })}</p>
                ) : null}
              </>
            ) : null}
          </div>
        </Card>

        <Card title={t("Résumé du lundi")}>
          <div className="stack">
            <Checkbox
              label={t("M'envoyer un résumé le lundi matin par e-mail, seulement s'il y a du nouveau")}
              checked={form.week_summary_enabled}
              onChange={(e) => set("week_summary_enabled", e.target.checked)}
            />
            <p className="muted small">{t("Vos nouvelles offres, vos relances à faire et vos candidatures de la semaine passée.")}</p>
            {form.week_summary_enabled && noEmail ? <Alert>{t(NO_EMAIL)}</Alert> : null}
          </div>
        </Card>

        <Card title={t("Relances")} voice="reminders">
          <Checkbox
            label={t("Me rappeler par e-mail les candidatures sans réponse depuis 7 jours")}
            checked={form.followup_emails_enabled}
            onChange={(e) => set("followup_emails_enabled", e.target.checked)}
          />
          {form.followup_emails_enabled && noEmail ? <Alert>{t(NO_EMAIL)}</Alert> : null}
        </Card>

        <Alert>{save.error instanceof Error ? save.error.message : ""}</Alert>
        <Alert kind="success">{save.isSuccess ? t("Préférences enregistrées.") : ""}</Alert>
        <div data-voice="save">
          <Button type="submit" busy={save.isPending}>
            {t("Enregistrer")}
          </Button>
        </div>
      </form>
    </div>
  );
}
