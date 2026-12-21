import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { post } from "../api/client";
import { validateFranceGeo } from "../api/profile";
import type { FranceGeo } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { AuthLayout } from "../components/AuthLayout";
import { GeoPicker } from "../components/GeoPicker";
import { SearchFields, type SearchValues } from "../components/SearchFields";
import { Alert, Button, Field, TextInput } from "../components/ui";

type Step = 1 | 2 | 3;

export function RegisterPage() {
  const navigate = useNavigate();
  const { login } = useAuth();
  const [step, setStep] = useState<Step>(1);
  const [account, setAccount] = useState({ full_name: "", email: "", password: "", phone: "" });
  const [search, setSearch] = useState<SearchValues>({
    target_job_title: "",
    contract_type: "CDI",
    experience_level: "confirme",
    target_sectors: [],
    job_max_age_days: 7,
  });
  const [geo, setGeo] = useState<FranceGeo>({
    admin_regions: [],
    selected_departments: [],
    selected_cities: [],
    all_cities: false,
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  function next(event: FormEvent) {
    event.preventDefault();
    setError("");
    if (step === 1 && account.password.length < 8) {
      setError("Le mot de passe doit faire au moins 8 caractères.");
      return;
    }
    if (step === 2 && search.target_job_title.trim().length < 2) {
      setError("Indiquez le poste visé.");
      return;
    }
    setStep((s) => (s + 1) as Step);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    const geoError = validateFranceGeo(geo);
    if (geoError) {
      setError(geoError);
      return;
    }
    setError("");
    setBusy(true);
    try {
      await post("/auth/register", {
        ...account,
        email: account.email.trim(),
        full_name: account.full_name.trim(),
        ...search,
        target_job_title: search.target_job_title.trim(),
        country: "France",
        selected_countries: ["France"],
        admin_regions: geo.admin_regions,
        selected_departments: geo.selected_departments,
        selected_cities: geo.all_cities ? [] : geo.selected_cities,
        all_cities: geo.all_cities,
        home_city: geo.all_cities ? "" : geo.selected_cities[0] ?? "",
        preferred_language: "fr",
      });
      await login(account.email.trim(), account.password);
      navigate("/", { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Inscription impossible.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout title="Créer un compte" subtitle={`Étape ${step} sur 3`}>
      {step === 1 ? (
        <form onSubmit={next} className="stack">
          <Field label="Nom complet">
            <TextInput
              required
              minLength={2}
              autoComplete="name"
              value={account.full_name}
              onChange={(e) => setAccount({ ...account, full_name: e.target.value })}
            />
          </Field>
          <Field label="E-mail">
            <TextInput
              type="email"
              required
              autoComplete="email"
              value={account.email}
              onChange={(e) => setAccount({ ...account, email: e.target.value })}
            />
          </Field>
          <Field label="Téléphone (facultatif)">
            <TextInput
              type="tel"
              autoComplete="tel"
              value={account.phone}
              onChange={(e) => setAccount({ ...account, phone: e.target.value })}
            />
          </Field>
          <Field label="Mot de passe" hint="8 caractères minimum">
            <TextInput
              type="password"
              required
              minLength={8}
              autoComplete="new-password"
              value={account.password}
              onChange={(e) => setAccount({ ...account, password: e.target.value })}
            />
          </Field>
          <Alert>{error}</Alert>
          <Button type="submit">Continuer</Button>
        </form>
      ) : null}

      {step === 2 ? (
        <form onSubmit={next} className="stack">
          <SearchFields value={search} onChange={setSearch} />
          <Alert>{error}</Alert>
          <div className="row">
            <Button type="button" variant="secondary" onClick={() => setStep(1)}>
              Retour
            </Button>
            <Button type="submit">Continuer</Button>
          </div>
        </form>
      ) : null}

      {step === 3 ? (
        <form onSubmit={submit} className="stack">
          <p className="muted">Où cherchez-vous ? (France)</p>
          <GeoPicker value={geo} onChange={setGeo} />
          <Alert>{error}</Alert>
          <div className="row">
            <Button type="button" variant="secondary" onClick={() => setStep(2)}>
              Retour
            </Button>
            <Button type="submit" busy={busy}>
              Créer mon compte
            </Button>
          </div>
        </form>
      ) : null}

      <div className="auth-links">
        <Link to="/connexion">J'ai déjà un compte</Link>
      </div>
    </AuthLayout>
  );
}
