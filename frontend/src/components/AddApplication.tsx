import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { t } from "../i18n";
import { useTrackOffer } from "./ElsewhereCard";
import { useFormOptions } from "./SearchFields";
import { Alert, Button, Card, Field, Select, TextArea, TextInput } from "./ui";

/** Day of the device: the one of the server may be yesterday. */
function today(): string {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
}

const EMPTY = { title: "", company: "", location: "", url: "", notes: "" };

/** An application sent outside DowsonBost, or an offer to apply to later. */
export function AddApplication({ onClose }: { onClose: () => void }) {
  const [values, setValues] = useState(EMPTY);
  const [status, setStatus] = useState("applied");
  const [appliedOn, setAppliedOn] = useState(today);
  const statuses = (useFormOptions().data?.application_statuses ?? []).filter(({ value }) => !["new", "archived"].includes(value));
  const track = useTrackOffer();
  const set = (name: keyof typeof EMPTY) => (event: { target: { value: string } }) => setValues({ ...values, [name]: event.target.value });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (track.isPending) return;
    const link = values.url.trim();
    track.mutate(
      {
        ...values,
        title: values.title.trim(),
        url: link && !/^https?:\/\//i.test(link) ? `https://${link}` : link,
        status,
        ...(status === "saved" || !appliedOn ? {} : { applied_on: appliedOn }),
      },
      { onSuccess: onClose },
    );
  }

  return (
    <Card title={t("Ajouter une candidature")}>
      <form className="stack" onSubmit={submit}>
        <p className="muted small">
          {t("Pour une offre trouvée ailleurs : vous la suivez ici avec les autres, et nous vous disons quand relancer.")}{" "}
          <Link to="/extension">{t("Enregistrer en un clic depuis n'importe quel site")}</Link>
        </p>
        <div className="grid-3">
          <Field label={t("Métier")}>
            <TextInput autoFocus required maxLength={200} placeholder={t("ex. Vendeur")} value={values.title} onChange={set("title")} />
          </Field>
          <Field label={t("Entreprise")}>
            <TextInput maxLength={160} placeholder={t("ex. Atelier Nova")} value={values.company} onChange={set("company")} />
          </Field>
          <Field label={t("Ville")}>
            <TextInput maxLength={160} placeholder={t("ex. Lyon")} value={values.location} onChange={set("location")} />
          </Field>
        </div>
        <div className="grid-3">
          <Field label={t("Où en êtes-vous ?")}>
            <Select value={status} onChange={(e) => setStatus(e.target.value)}>
              {statuses.map(({ value, label }) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>
          {status === "saved" ? null : (
            <Field label={t("Envoyée le")}>
              <TextInput type="date" max={today()} value={appliedOn} onChange={(e) => setAppliedOn(e.target.value)} />
            </Field>
          )}
          <Field label={t("Lien de l'offre (facultatif)")}>
            <TextInput inputMode="url" maxLength={2000} placeholder={"https://"} value={values.url} onChange={set("url")} />
          </Field>
        </div>
        <Field label={t("Notes (facultatif)")}>
          <TextArea rows={2} maxLength={5000} value={values.notes} onChange={set("notes")} />
        </Field>
        <Alert>{track.error instanceof Error ? track.error.message : ""}</Alert>
        <div className="row">
          <Button type="submit" busy={track.isPending}>
            {t("Ajouter")}
          </Button>
          <Button type="button" variant="secondary" onClick={onClose}>
            {t("Annuler")}
          </Button>
        </div>
      </form>
    </Card>
  );
}
