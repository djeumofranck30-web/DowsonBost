import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { get, post, setToken } from "../api/client";
import type { User } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { downloadText } from "../lib/download";
import { Alert, Button, Field, FoldCard, TextInput } from "./ui";
import { rich, t } from "../i18n";
import "../auth/auth.css";

interface Status {
  enabled: boolean;
  recovery_left: number;
}

interface Key {
  secret: string;
  uri: string;
  qr: string;
}

const PATH = "/me/two-factor";
const text = (error: unknown) => (error instanceof Error ? error.message : "");
const groups = (secret: string) => secret.replace(/(.{4})(?=.)/g, "$1 ");

/** Turn two-factor authentication on or off. */
export function TwoFactorCard() {
  const queryClient = useQueryClient();
  const { data } = useQuery({ queryKey: ["two-factor"], queryFn: () => get<Status>(PATH) });
  const { user, setUser } = useAuth();
  const [key, setKey] = useState<Key | null>(null);
  const [codes, setCodes] = useState<string[]>([]);

  async function refresh() {
    setUser(await get<User>("/users/me"));
    await queryClient.invalidateQueries({ queryKey: ["two-factor"] });
  }

  if (!data) return null;
  return (
    <FoldCard
      voice="two-factor"
      title={t("Double authentification")}
      summary={data.enabled ? t("Activée") : t("Désactivée : un mot de passe volé suffit pour entrer")}
    >
      {codes.length ? (
        <RecoveryCodes codes={codes} onDone={() => setCodes([])} />
      ) : data.enabled ? (
        <TurnOff left={data.recovery_left} onDone={refresh} />
      ) : key ? (
        <Scan
          accountKey={key}
          onCancel={() => setKey(null)}
          onDone={(recovery) => {
            setKey(null);
            setCodes(recovery);
            void refresh();
          }}
        />
      ) : user?.has_password === false ? (
        <p>
          {rich("Votre compte n'a pas de mot de passe. Avant d'activer cette protection, {link}.", {
            link: <Link to="/mot-de-passe-oublie">{t("créez un mot de passe")}</Link>,
          })}
        </p>
      ) : (
        <Start candidate={user?.account_type === "candidate"} onKey={setKey} />
      )}
    </FoldCard>
  );
}

function Password({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return (
    <Field label={t("Mot de passe actuel")}>
      <TextInput type="password" required autoComplete="current-password" value={value} onChange={(e) => onChange(e.target.value)} />
    </Field>
  );
}

function Code({ value, onChange, hint }: { value: string; onChange: (value: string) => void; hint?: string }) {
  return (
    <Field label={t("Code à 6 chiffres")} hint={hint}>
      <TextInput required autoComplete="one-time-code" value={value} onChange={(e) => onChange(e.target.value)} />
    </Field>
  );
}

const onSubmit = (run: () => void) => (event: FormEvent) => {
  event.preventDefault();
  run();
};

function Start({ candidate, onKey }: { candidate: boolean; onKey: (key: Key) => void }) {
  const [password, setPassword] = useState("");
  const start = useMutation({ mutationFn: () => post<Key>(`${PATH}/setup`, { password }), onSuccess: onKey });
  return (
    <form className="stack" onSubmit={onSubmit(() => start.mutate())}>
      <p>
        {candidate
          ? t("À chaque connexion, vous entrez en plus un code affiché par votre téléphone. Votre CV et vos candidatures restent protégés même si votre mot de passe est volé.")
          : t("À chaque connexion, vous entrez en plus un code affiché par votre téléphone. Les CV des candidats restent protégés même si votre mot de passe est volé.")}
      </p>
      <p className="muted small">
        {t("Il faut une application de codes gratuite, par exemple Google Authenticator, Microsoft Authenticator ou 2FAS.")}
      </p>
      <Password value={password} onChange={setPassword} />
      <Alert>{text(start.error)}</Alert>
      <div>
        <Button type="submit" busy={start.isPending}>
          {t("Activer")}
        </Button>
      </div>
    </form>
  );
}

function Scan({ accountKey, onCancel, onDone }: { accountKey: Key; onCancel: () => void; onDone: (codes: string[]) => void }) {
  const [code, setCode] = useState("");
  const enable = useMutation({
    mutationFn: () => post<{ recovery_codes: string[]; access_token: string }>(`${PATH}/enable`, { code }),
    onSuccess: (answer) => {
      setToken(answer.access_token); // sessions opened without a code have just been closed
      onDone(answer.recovery_codes);
    },
  });
  return (
    <form className="stack" onSubmit={onSubmit(() => enable.mutate())}>
      <div className="two-factor-key">
        <img src={accountKey.qr} alt={t("QR code à scanner")} />
        <div>
          <p>{t("1. Dans votre application de codes, ajoutez un compte et scannez ce QR code.")}</p>
          <p>
            <a href={accountKey.uri}>{t("Sur ce téléphone : ouvrir l'application")}</a>
          </p>
          <p className="muted small">
            {t("Sans appareil photo, entrez cette clé :")} <code>{groups(accountKey.secret)}</code>
          </p>
        </div>
      </div>
      <p>{t("2. Entrez le code affiché par l'application.")}</p>
      <Code value={code} onChange={setCode} />
      <Alert>{text(enable.error)}</Alert>
      <div className="row">
        <Button type="button" variant="secondary" onClick={onCancel}>
          {t("Annuler")}
        </Button>
        <Button type="submit" busy={enable.isPending}>
          {t("Vérifier et activer")}
        </Button>
      </div>
    </form>
  );
}

function RecoveryCodes({ codes, onDone }: { codes: string[]; onDone: () => void }) {
  return (
    <div className="stack">
      <Alert kind="success">{t("La double authentification est activée.")}</Alert>
      <p>
        {t("Gardez ces codes de secours en lieu sûr, hors de votre téléphone. Chacun remplace une fois le code de l'application si vous perdez votre téléphone. Ils ne seront plus affichés.")}
      </p>
      <ul className="recovery-codes">
        {codes.map((code) => (
          <li key={code}>{code}</li>
        ))}
      </ul>
      <div className="row">
        <Button
          type="button"
          variant="secondary"
          onClick={() => downloadText("dowsonbost-codes-de-secours.txt", `${codes.join("\n")}\n`, "text/plain")}
        >
          {t("Télécharger les codes")}
        </Button>
        <Button type="button" onClick={onDone}>
          {t("J'ai gardé mes codes")}
        </Button>
      </div>
    </div>
  );
}

function TurnOff({ left, onDone }: { left: number; onDone: () => Promise<void> }) {
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const disable = useMutation({ mutationFn: () => post(`${PATH}/disable`, { password, code }), onSuccess: onDone });
  return (
    <form className="stack" onSubmit={onSubmit(() => disable.mutate())}>
      <Alert kind="success">{t("La double authentification est activée.")}</Alert>
      <p className="muted small">
        {t("Codes de secours restants : {count}. Pour en obtenir de nouveaux ou changer de téléphone, désactivez puis réactivez.", { count: left })}
      </p>
      <div className="grid-2">
        <Password value={password} onChange={setPassword} />
        <Code value={code} onChange={setCode} hint={t("Ou un code de secours")} />
      </div>
      <Alert>{text(disable.error)}</Alert>
      <div>
        <Button type="submit" variant="danger" busy={disable.isPending}>
          {t("Désactiver")}
        </Button>
      </div>
    </form>
  );
}
