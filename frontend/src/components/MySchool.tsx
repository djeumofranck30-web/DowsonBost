import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { del, patch } from "../api/client";
import { useMySchool, useStoreMySchool, type MySchool, type MySchoolAnswer } from "../api/school";
import { t } from "../i18n";
import { formatDate } from "../lib/format";
import { Alert, Button, Card, Checkbox } from "./ui";

/** Said before joining, and again each time the choice can be changed. */
export function WhatSchoolSees({ school }: { school: string }) {
  return (
    <ul className="plain-list">
      <li>{t("{school} voit combien d'élèves ont trouvé un contrat. Vous êtes compté dans ce nombre.", { school })}</li>
      <li>{t("Votre nom reste caché, sauf si vous choisissez de le montrer.")}</li>
      <li>{t("L'école ne voit jamais votre CV, vos candidatures, vos messages ni le nom de l'entreprise.")}</li>
      <li>{t("Elle peut vous envoyer des offres sur votre accueil. Elle ne sait pas si vous les ouvrez.")}</li>
      <li>{t("Si vous postulez à une offre partagée par votre école, l'entreprise vous compte parmi les candidatures venues d'écoles. Elle ne voit pas le nom de votre école.")}</li>
    </ul>
  );
}

function SchoolChoices({ school }: { school: MySchool }) {
  const store = useStoreMySchool();
  const [leaving, setLeaving] = useState(false);
  const change = useMutation({
    mutationFn: (choice: { show_name?: boolean; found?: boolean }) => patch<MySchoolAnswer>("/me/school", choice),
    onSuccess: store,
  });
  const leave = useMutation({ mutationFn: () => del<MySchoolAnswer>("/me/school"), onSuccess: store });
  const problem = change.error ?? leave.error;
  return (
    <Card title={school.name} voice="school">
      <div className="stack">
        {school.found ? (
          <Alert kind="success">
            {school.found_by === "hire"
              ? t("Bravo ! Une entreprise vous a retenu sur DowsonBost : votre école vous compte parmi ceux qui ont trouvé.")
              : t("Bravo ! Votre école vous compte parmi ceux qui ont trouvé.")}
          </Alert>
        ) : (
          <p>{t("Dès que vous avez signé, dites-le ici : votre école saura qu'un élève de plus a trouvé.")}</p>
        )}
        <div className="row">
          <Button
            type="button"
            variant={school.found ? "secondary" : "primary"}
            busy={change.isPending && change.variables.found !== undefined}
            onClick={() => change.mutate({ found: !school.found })}
          >
            {school.found ? t("Je cherche encore") : t("J'ai trouvé un contrat")}
          </Button>
        </div>
        <Checkbox
          label={t("Montrer mon nom à mon école")}
          checked={school.show_name}
          busy={change.isPending}
          onChange={(event) => change.mutate({ show_name: event.target.checked })}
        />
        <details>
          <summary>{t("Ce que mon école voit")}</summary>
          <WhatSchoolSees school={school.name} />
          <p className="muted small">{t("Vous avez donné votre accord le {date}.", { date: formatDate(school.joined_at, false) })}</p>
          {leaving ? (
            <div className="row">
              <Button type="button" variant="danger" busy={leave.isPending} onClick={() => leave.mutate()}>
                {t("Quitter {school}", { school: school.name })}
              </Button>
              <Button type="button" variant="secondary" onClick={() => setLeaving(false)}>
                {t("Annuler")}
              </Button>
            </div>
          ) : (
            <button type="button" className="link-button" onClick={() => setLeaving(true)}>
              {t("Retirer mon accord")}
            </button>
          )}
        </details>
        <Alert>{problem instanceof Error ? problem.message : ""}</Alert>
      </div>
    </Card>
  );
}

/** Asked once a month to those who still search, so that the figures of the school stay right. */
export function SchoolQuestion({ school }: { school: string }) {
  const queryClient = useQueryClient();
  const store = useStoreMySchool();
  const answer = useMutation({
    mutationFn: (found: boolean) => patch<MySchoolAnswer>("/me/school", { found }),
    onSuccess: store,
  });
  // The rest of the home page moves only once the answer has been read.
  const later = () => void queryClient.invalidateQueries({ queryKey: ["today"] });
  if (answer.isSuccess) {
    return (
      <Alert kind="success">
        {answer.variables ? t("Bravo ! Votre école vous compte parmi ceux qui ont trouvé.") : t("C'est noté, bon courage pour la suite. Nous vous le redemanderons dans un mois.")}{" "}
        <button type="button" className="link-button" onClick={later}>
          {t("Fermer")}
        </button>
      </Alert>
    );
  }
  return (
    <Card title={t("Avez-vous trouvé un contrat ?")}>
      <div className="stack">
        <p>{t("{school} voit seulement combien d'élèves ont trouvé, et votre nom si vous avez choisi de le montrer.", { school })}</p>
        <div className="row">
          <Button type="button" busy={answer.isPending} onClick={() => answer.mutate(true)}>
            {t("Oui, j'ai trouvé")}
          </Button>
          <Button type="button" variant="secondary" busy={answer.isPending} onClick={() => answer.mutate(false)}>
            {t("Je cherche encore")}
          </Button>
        </div>
        <Alert>{answer.error instanceof Error ? answer.error.message : ""}</Alert>
      </div>
    </Card>
  );
}

/** The school has not answered yet. */
export function SchoolRequest({ name, asked_at }: { name: string; asked_at: string }) {
  const store = useStoreMySchool();
  const cancel = useMutation({ mutationFn: () => del<MySchoolAnswer>("/me/school/request"), onSuccess: store });
  return (
    <div className="stack">
      <p role="status">{t("Demande envoyée à {school} le {date}. Vous recevrez un e-mail dès sa réponse.", { school: name, date: formatDate(asked_at, false) })}</p>
      <div>
        <button type="button" className="link-button" disabled={cancel.isPending} onClick={() => cancel.mutate()}>
          {t("Annuler ma demande")}
        </button>
      </div>
      <Alert>{cancel.error instanceof Error ? cancel.error.message : ""}</Alert>
    </div>
  );
}

/** Nothing for those who did not join a school. */
export function MySchoolCard() {
  const { school, request } = useMySchool().data ?? {};
  return (
    <>
      {school ? <SchoolChoices school={school} /> : null}
      {request && !request.refused ? (
        <Card title={request.name}>
          <SchoolRequest {...request} />
        </Card>
      ) : null}
    </>
  );
}
