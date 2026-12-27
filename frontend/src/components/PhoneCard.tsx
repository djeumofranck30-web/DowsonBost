import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { isApplePhone, isInstalled, useInstall } from "../lib/install";
import { checkPush, choosePush, pushKey, pushSupported, testPush, turnOffPush, turnOnPush, type PushChoices } from "../lib/push";
import { msg, t } from "../i18n";
import { Alert, Button, Card, Checkbox } from "./ui";

const CHOICES: Array<[keyof PushChoices, string]> = [
  ["messages", msg("Un message d'une entreprise ou du support")],
  ["interviews", msg("Un entretien : proposition, annulation et rappel la veille")],
  ["offers", msg("De nouvelles offres qui me correspondent, ou d'une entreprise que je suis")],
  ["week", msg("Mon résumé du lundi, seulement s'il y a du nouveau")],
];

/** DowsonBost as an app, and its notifications on this device. */
export function PhoneCard() {
  const install = useInstall();
  // On an iPhone, a tab of Safari has no notifications: the icon comes first.
  const iconFirst = isApplePhone() && !isInstalled();
  return (
    <Card title={t("DowsonBost sur cet appareil")}>
      <div className="stack">
        {install ? (
          <div className="row">
            <Button type="button" variant="secondary" onClick={() => void install()}>
              {t("Installer DowsonBost")}
            </Button>
            <span className="muted small">{t("Le site s'ouvre alors comme une application, depuis son icône.")}</span>
          </div>
        ) : null}
        {iconFirst ? <AppleSteps /> : <Notifications />}
      </div>
    </Card>
  );
}

function AppleSteps() {
  return (
    <>
      <p>{t("Sur iPhone et iPad, il faut d'abord installer le site pour recevoir des notifications :")}</p>
      <ol>
        <li>{t("Ouvrez DowsonBost dans Safari, touchez les trois points ou le bouton de partage, puis « Partager ».")}</li>
        <li>{t("Choisissez « Sur l'écran d'accueil », puis « Ajouter ».")}</li>
        <li>{t("Ouvrez DowsonBost depuis sa nouvelle icône et connectez-vous.")}</li>
        <li>{t("Revenez sur cette page pour activer les notifications.")}</li>
      </ol>
      <p className="muted small">{t("Il faut iOS 16.4 ou une version plus récente.")}</p>
    </>
  );
}

function Notifications() {
  const queryClient = useQueryClient();
  const supported = pushSupported();
  const key = useQuery({ queryKey: ["push", "key"], queryFn: pushKey, enabled: supported });
  const state = useQuery({ queryKey: ["push", "choices"], queryFn: checkPush, enabled: supported });
  const change = useMutation({
    mutationFn: (action: () => Promise<PushChoices | null>) => action(),
    onSuccess: (choices) => queryClient.setQueryData(["push", "choices"], choices),
  });
  const test = useMutation({ mutationFn: testPush });

  if (!supported) return <p className="muted">{t("Ce navigateur ne sait pas afficher de notifications.")}</p>;
  if (key.isLoading || state.isLoading) return null;
  const problem = key.error ?? state.error ?? change.error ?? test.error;
  if (key.data && !key.data.key) return <p className="muted">{t("Les notifications ne sont pas encore disponibles sur ce site.")}</p>;
  const siteKey = key.data?.key;
  const choices = state.data;
  const refused = Notification.permission === "denied";
  return (
    <>
      {choices ? (
        <>
          <p>{t("Me prévenir sur cet appareil pour :")}</p>
          {CHOICES.map(([name, label]) => (
            <Checkbox
              key={name}
              label={t(label)}
              checked={choices[name]}
              disabled={change.isPending}
              onChange={() => change.mutate(() => choosePush({ ...choices, [name]: !choices[name] }))}
            />
          ))}
          <div className="row">
            <Button type="button" variant="secondary" busy={test.isPending} onClick={() => test.mutate()}>
              {t("Envoyer un essai")}
            </Button>
            <Button type="button" variant="secondary" disabled={change.isPending} onClick={() => change.mutate(turnOffPush)}>
              {t("Désactiver les notifications")}
            </Button>
          </div>
          <p className="muted small">{t("Vos e-mails ne changent pas. Se déconnecter coupe les notifications de cet appareil.")}</p>
        </>
      ) : (
        <>
          <p>{t("Soyez prévenu d'un message, d'un entretien ou d'une nouvelle offre, même quand le site est fermé.")}</p>
          {refused ? (
            <Alert kind="info">{t("Les notifications de ce site sont bloquées. Autorisez-les dans les réglages de votre navigateur ou de votre téléphone, puis rechargez la page.")}</Alert>
          ) : (
            <div>
              <Button type="button" busy={change.isPending} disabled={!siteKey} onClick={() => siteKey && change.mutate(() => turnOnPush(siteKey))}>
                {t("Activer les notifications")}
              </Button>
            </div>
          )}
        </>
      )}
      <Alert kind="success">{choices && test.data === true ? t("Essai envoyé. Il arrive en quelques secondes.") : ""}</Alert>
      <Alert>{choices && test.data === false ? t("L'essai n'est pas parti. Désactivez puis réactivez les notifications.") : ""}</Alert>
      <Alert>{problem instanceof Error ? problem.message : ""}</Alert>
    </>
  );
}
