import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { del, get, patch, post } from "../api/client";
import { asList, profilePayload, searchAreaFromUser, validateSearchArea } from "../api/profile";
import type { SearchArea, User } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { AreaPicker, useCountrySchemas } from "../components/AreaPicker";
import { ProfilePhotoEditor } from "../components/ProfilePhoto";
import { SearchFields, useFormOptions, type SearchValues } from "../components/SearchFields";
import { Alert, Button, Card, Field, Select, TextArea, TextInput } from "../components/ui";
import { downloadText } from "../lib/download";

function searchValuesFrom(user: User): SearchValues {
  return {
    target_job_title: user.target_job_title ?? "",
    contract_type: user.contract_type ?? "CDI",
    experience_level: user.experience_level ?? "confirme",
    target_sectors: asList<string>(user.target_sectors),
    job_max_age_days: user.job_max_age_days ?? 7,
  };
}

function ProfileForm({ user }: { user: User }) {
  const { setUser } = useAuth();
  const queryClient = useQueryClient();
  const [identity, setIdentity] = useState({
    full_name: user.full_name ?? "",
    phone: user.phone ?? "",
    portfolio_url: user.portfolio_url ?? "",
  });
  const [search, setSearch] = useState<SearchValues>(() => searchValuesFrom(user));
  const [area, setArea] = useState<SearchArea>(() => searchAreaFromUser(user));
  const schemas = useCountrySchemas(area.countries);
  const [details, setDetails] = useState({
    skills_text: user.skills_text ?? "",
    diplomas_text: user.diplomas_text ?? "",
    experiences_text: user.experiences_text ?? "",
  });
  const [error, setError] = useState("");

  const save = useMutation({
    mutationFn: () =>
      patch<{ message: string; user: User }>(
        "/users/me",
        profilePayload(user, { ...identity, ...search, ...details, area }),
      ),
    onSuccess: (res) => {
      setUser(res.user);
      queryClient.invalidateQueries({ queryKey: ["workspace"] });
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    const geoError = validateSearchArea(area, schemas);
    setError(geoError ?? "");
    if (!geoError) save.mutate();
  }

  return (
    <form onSubmit={onSubmit} className="stack">
      <Card title="Identité">
        <div className="grid-2">
          <Field label="Nom complet">
            <TextInput
              required
              minLength={2}
              value={identity.full_name}
              onChange={(e) => setIdentity({ ...identity, full_name: e.target.value })}
            />
          </Field>
          <Field label="E-mail" hint="L'e-mail du compte ne se modifie pas.">
            <TextInput value={user.email} disabled />
          </Field>
          <Field label="Téléphone">
            <TextInput value={identity.phone} onChange={(e) => setIdentity({ ...identity, phone: e.target.value })} />
          </Field>
          <Field label="Portfolio / LinkedIn">
            <TextInput
              type="url"
              value={identity.portfolio_url}
              onChange={(e) => setIdentity({ ...identity, portfolio_url: e.target.value })}
            />
          </Field>
        </div>
      </Card>

      <Card title="Recherche">
        <SearchFields value={search} onChange={setSearch} />
      </Card>

      <Card title="Zone de recherche">
        <AreaPicker value={area} onChange={setArea} />
      </Card>

      <Card title="Parcours (utilisé pour vos lettres et le CV adapté)">
        <Field label="Compétences">
          <TextArea value={details.skills_text} onChange={(e) => setDetails({ ...details, skills_text: e.target.value })} />
        </Field>
        <Field label="Diplômes">
          <TextArea
            value={details.diplomas_text}
            onChange={(e) => setDetails({ ...details, diplomas_text: e.target.value })}
          />
        </Field>
        <Field label="Expériences">
          <TextArea
            value={details.experiences_text}
            onChange={(e) => setDetails({ ...details, experiences_text: e.target.value })}
          />
        </Field>
      </Card>

      <Alert>{error || (save.error instanceof Error ? save.error.message : "")}</Alert>
      <Alert kind="success">{save.isSuccess ? save.data.message || "Profil enregistré." : ""}</Alert>
      <div>
        <Button type="submit" busy={save.isPending}>
          Enregistrer le profil
        </Button>
      </div>
    </form>
  );
}

function PhotoAndLanguageCard({ user }: { user: User }) {
  const { setUser } = useAuth();
  const options = useFormOptions().data;
  const languages = options?.languages ?? [];
  const letterInFrench = !(options?.letter_languages ?? []).includes(user.preferred_language ?? "fr");
  const change = useMutation({
    mutationFn: (preferred_language: string) =>
      patch<{ message: string; user: User }>("/users/me/language", { preferred_language }),
    onSuccess: (res) => setUser(res.user),
  });
  return (
    <Card title="Photo et langue">
      <div className="stack">
        <ProfilePhotoEditor userId={user.id} name={user.full_name} />
        <Field
          label="Langue"
          hint="Langue des prochaines lettres de motivation, des e-mails et des messages du serveur. L'interface et le CV adapté restent en français."
        >
          <Select
            value={user.preferred_language ?? "fr"}
            disabled={change.isPending}
            onChange={(e) => change.mutate(e.target.value)}
          >
            {languages.map((language) => (
              <option key={language.value} value={language.value}>
                {language.label}
              </option>
            ))}
          </Select>
        </Field>
        {options && letterInFrench ? (
          <Alert kind="info">
            Vos lettres de motivation restent en français : le PDF ne sait pas encore afficher tous les caractères de cette
            langue.
          </Alert>
        ) : null}
        <Alert>{change.error instanceof Error ? change.error.message : ""}</Alert>
        <Alert kind="success">{change.isSuccess ? change.data.message : ""}</Alert>
      </div>
    </Card>
  );
}

function PasswordCard() {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const change = useMutation({
    mutationFn: () => post<{ message: string }>("/users/me/password", { current_password: current, new_password: next }),
    onSuccess: () => {
      setCurrent("");
      setNext("");
    },
  });
  return (
    <Card title="Mot de passe">
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          change.mutate();
        }}
      >
        <div className="grid-2">
          <Field label="Mot de passe actuel">
            <TextInput
              type="password"
              autoComplete="current-password"
              required
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
            />
          </Field>
          <Field label="Nouveau mot de passe" hint="8 caractères minimum">
            <TextInput
              type="password"
              autoComplete="new-password"
              required
              minLength={8}
              value={next}
              onChange={(e) => setNext(e.target.value)}
            />
          </Field>
        </div>
        <Alert>{change.error instanceof Error ? change.error.message : ""}</Alert>
        <Alert kind="success">{change.isSuccess ? change.data.message : ""}</Alert>
        <div>
          <Button type="submit" variant="secondary" busy={change.isPending}>
            Changer le mot de passe
          </Button>
        </div>
      </form>
    </Card>
  );
}

function DataCard() {
  const { logout } = useAuth();
  const [confirmText, setConfirmText] = useState("");
  const [error, setError] = useState("");

  async function exportData() {
    setError("");
    try {
      const data = await get<unknown>("/users/me/export");
      downloadText("dowsonbost-mes-donnees.json", JSON.stringify(data, null, 2), "application/json");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Export impossible.");
    }
  }

  const remove = useMutation({ mutationFn: () => del("/users/me"), onSuccess: logout });

  return (
    <Card title="Mes données">
      <div className="stack">
        <div>
          <Button type="button" variant="secondary" onClick={exportData}>
            Télécharger mes données (RGPD)
          </Button>
        </div>
        <Field label="Supprimer mon compte" hint="Tapez SUPPRIMER pour confirmer. Cette action est définitive.">
          <TextInput value={confirmText} onChange={(e) => setConfirmText(e.target.value)} />
        </Field>
        <Alert>{error || (remove.error instanceof Error ? remove.error.message : "")}</Alert>
        <div>
          <Button
            type="button"
            variant="danger"
            disabled={confirmText !== "SUPPRIMER"}
            busy={remove.isPending}
            onClick={() => remove.mutate()}
          >
            Supprimer définitivement mon compte
          </Button>
        </div>
      </div>
    </Card>
  );
}

export function ProfilePage() {
  const { user } = useAuth();
  if (!user) return null;
  return (
    <div className="page">
      <h1>Profil</h1>
      <PhotoAndLanguageCard user={user} />
      <ProfileForm key={user.id} user={user} />
      <PasswordCard />
      <DataCard />
    </div>
  );
}
