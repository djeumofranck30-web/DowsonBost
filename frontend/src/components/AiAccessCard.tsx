import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { post, put } from "../api/client";
import { AI_ACCESS, useAiAccess, type AiAccess } from "../api/minors";
import { rich, t } from "../i18n";
import { formatDate } from "../lib/format";
import { BirthDateField } from "./BirthDateField";
import { Alert, Button, Card, Field, TextInput } from "./ui";

/** Why the AI is still closed on this account, and the one thing to do about it. Nothing once it is open. */
export function AiAccessCard() {
  const { data } = useAiAccess();
  if (!data || data.state === "open") return null;
  if (data.state === "ask_age") return <AskAge />;
  if (data.state === "too_young") {
    return (
      <Card title={t("L'intelligence artificielle est fermée")}>
        <p>{t("DowsonBost est ouvert à partir de 16 ans. Si votre date de naissance est fausse, écrivez à l'aide pour la corriger.")}</p>
      </Card>
    );
  }
  return <AskParent access={data} />;
}

function useSave<Values>(send: (values: Values) => Promise<AiAccess>) {
  const queryClient = useQueryClient();
  return useMutation({ mutationFn: send, onSuccess: (access) => queryClient.setQueryData(AI_ACCESS, access) });
}

function AskAge() {
  const [birthDate, setBirthDate] = useState("");
  const save = useSave((birth_date: string) => put<AiAccess>("/me/birth-date", { birth_date }));
  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate(birthDate);
  }
  return (
    <Card title={t("Quelle est votre date de naissance ?")}>
      <form className="stack" onSubmit={submit}>
        <p>{t("Elle ouvre l'intelligence artificielle : lecture du CV, scores, lettres et entretiens. Vérifiez-la bien, vous ne pourrez pas la changer ensuite.")}</p>
        <BirthDateField value={birthDate} onChange={setBirthDate} />
        <Alert>{save.error?.message}</Alert>
        <div>
          <Button type="submit" busy={save.isPending}>{t("Enregistrer")}</Button>
        </div>
      </form>
    </Card>
  );
}

function AskParent({ access }: { access: AiAccess }) {
  const waiting = access.state === "waiting";
  const [other, setOther] = useState(false);
  const [email, setEmail] = useState("");
  const ask = useSave((parent_email: string) => post<AiAccess>("/me/parental-consent", { parent_email }));
  function submit(event: FormEvent) {
    event.preventDefault();
    ask.mutate(email.trim(), { onSuccess: () => setOther(false) });
  }
  return (
    <Card title={waiting ? t("En attente de l'accord de votre parent") : t("Demandez l'accord d'un parent")}>
      <div className="stack">
        {access.state === "refused" ? <Alert kind="info">{t("Votre parent n'a pas donné son accord. Parlez-en ensemble : vous pourrez lui envoyer une nouvelle demande.")}</Alert> : null}
        {access.state === "withdrawn" ? <Alert kind="info">{t("Votre parent a retiré son accord. L'intelligence artificielle est fermée sur votre compte.")}</Alert> : null}
        {waiting ? (
          <p>
            {rich("E-mail envoyé à {email} le {date}. Tout s'ouvrira ici dès sa réponse.", {
              email: <strong>{access.parent_email}</strong>,
              date: formatDate(access.asked_at),
            })}
          </p>
        ) : (
          <p>{t("Vous avez moins de 18 ans. Un parent doit accepter que l'intelligence artificielle lise votre CV et vous aide. Il reçoit un e-mail et répond en un clic, sans créer de compte.")}</p>
        )}
        <p className="muted small">{t("En attendant, vous pouvez chercher des offres, postuler et suivre vos candidatures.")}</p>
        {waiting && !other ? (
          <div className="row">
            <Button type="button" variant="secondary" busy={ask.isPending} onClick={() => ask.mutate(access.parent_email)}>
              {t("Renvoyer l'e-mail")}
            </Button>
            <button type="button" className="link-button" onClick={() => setOther(true)}>
              {t("Changer l'adresse")}
            </button>
          </div>
        ) : (
          <form className="stack" onSubmit={submit}>
            <Field label={t("E-mail de votre parent")} hint={t("Votre père, votre mère ou votre tuteur légal.")}>
              <TextInput type="email" required autoComplete="off" value={email} onChange={(e) => setEmail(e.target.value)} />
            </Field>
            <div>
              <Button type="submit" busy={ask.isPending}>{t("Envoyer la demande")}</Button>
            </div>
          </form>
        )}
        <Alert kind="success">{ask.isSuccess && waiting ? t("La demande est partie. Dites à votre parent de regarder aussi ses indésirables.") : ""}</Alert>
        <Alert>{ask.error?.message}</Alert>
      </div>
    </Card>
  );
}
