import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { del, patch } from "../api/client";
import { useMySchool, useStoreMySchool, type Progress, type MySchool, type MySchoolAnswer } from "../api/school";
import { t } from "../i18n";
import { useArrival } from "../lib/arrival";
import { formatDate, formatMoment } from "../lib/format";
import { MyPlacement } from "./Placement";
import { Alert, Button, Card, Checkbox } from "./ui";

/** Said before joining, and again each time the choice can be changed. */
export function WhatSchoolSees({ school }: { school: string }) {
  return (
    <ul className="plain-list">
      <li>{t("{school} voit combien d'élèves ont trouvé un contrat. Vous êtes compté dans ce nombre.", { school })}</li>
      <li>{t("Votre nom reste caché, sauf si vous choisissez de le montrer.")}</li>
      <li>{t("L'école ne voit jamais votre CV, vos lettres, vos messages ni où vous postulez.")}</li>
      <li>{t("Un suivi individuel n'existe que si vous l'acceptez : vos conseillers voient alors votre nom, le métier que vous cherchez et combien vous avez de candidatures et d'entretiens.")}</li>
      <li>{t("Avec ce suivi, vos conseillers sont prévenus si votre recherche dure, pour vous aider. L'entreprise où vous travaillez et votre tuteur ne leur sont montrés que si vous les donnez.")}</li>
      <li>{t("6 et 12 mois après votre formation, une question vous est posée sur votre situation. L'école lit des totaux, jamais votre réponse.")}</li>
      <li>{t("Elle peut vous envoyer des offres sur votre accueil. Elle ne sait pas si vous les ouvrez.")}</li>
      <li>{t("Si vous postulez à une offre partagée par votre école, l'entreprise vous compte parmi les candidatures venues d'écoles. Elle ne voit pas le nom de votre école.")}</li>
    </ul>
  );
}

/** What the advisers of the school read about one student. The same on both sides. */
export function ProgressLine({ progress }: { progress: Progress }) {
  return (
    <p className="muted small">
      {[
        progress.cv ? t("CV déposé") : t("Pas encore de CV"),
        t("analyses : {count}", { count: progress.analyses }),
        t("candidatures : {count}", { count: progress.applications }),
        t("entretiens : {count}", { count: progress.interviews }),
        progress.last_seen_at ? t("vu le {date}", { date: formatDate(progress.last_seen_at, false) }) : "",
      ]
        .filter(Boolean)
        .join(" · ")}
    </p>
  );
}

/** The follow-up, once the student agreed: all that the school sees and writes is shown here. */
function FollowUp({ school }: { school: MySchool }) {
  const { progress, notes, help } = school;
  if (!progress) return null;
  return (
    <div className="stack">
      {progress.meets_at ? (
        <Alert kind="info">
          <strong>{t("Rendez-vous avec votre école : {date}", { date: formatMoment(progress.meets_at) })}</strong>
          {progress.meets_place ? <p>{progress.meets_place}</p> : null}
        </Alert>
      ) : null}
      <div>
        <p className="field-label">{t("Votre école voit :")}</p>
        <ProgressLine progress={progress} />
      </div>
      {help?.length ? <Alert kind="info">{t("Votre recherche dure : votre école en est prévenue, pour vous proposer son aide. Vous pouvez aussi la contacter vous-même.")}</Alert> : null}
      {notes?.length ? (
        <ul className="plain-list">
          {notes.map((note) => (
            <li key={note.id}>
              <span className="pre">{note.body}</span>{" "}
              <span className="muted small">
                {[note.author, formatDate(note.created_at, false)].filter(Boolean).join(" · ")}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
      {school.found || school.placement || school.placement_asked_at ? <MyPlacement school={school} /> : null}
    </div>
  );
}

function SchoolChoices({ school }: { school: MySchool }) {
  const store = useStoreMySchool();
  const [leaving, setLeaving] = useState(false);
  const change = useMutation({
    mutationFn: (choice: { show_name?: boolean; found?: boolean; follow?: boolean }) => patch<MySchoolAnswer>("/me/school", choice),
    onSuccess: store,
  });
  const leave = useMutation({ mutationFn: () => del<MySchoolAnswer>("/me/school"), onSuccess: store });
  const problem = change.error ?? leave.error;
  return (
    <Card id="ecole" title={school.name} voice="school">
      <div className="stack">
        {school.group ? <p className="muted">{t("Votre groupe : {group}", { group: school.group })}</p> : null}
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
        <Checkbox
          label={t("Accepter un suivi individuel : mon conseiller voit mon nom, le métier que je cherche et le nombre de mes candidatures et entretiens")}
          checked={Boolean(school.follow)}
          busy={change.isPending}
          onChange={(event) => change.mutate({ follow: event.target.checked })}
        />
        <p className="muted small">{t("Jamais vos lettres, votre CV ni où vous postulez. Si vous arrêtez, les notes, le rendez-vous et les visites en entreprise sont effacés.")}</p>
        <FollowUp school={school} />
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
  useArrival("ecole", Boolean(school || request));
  return (
    <>
      {school ? <SchoolChoices school={school} /> : null}
      {request && !request.refused ? (
        <Card id="ecole" title={request.name}>
          <SchoolRequest {...request} />
        </Card>
      ) : null}
    </>
  );
}

/** On the pages of offers: leads to the card above, which is in the profile. */
export function MySchoolLink() {
  const { school, request } = useMySchool().data ?? {};
  const name = school?.name ?? (request && !request.refused ? request.name : "");
  if (!name) return null;
  return (
    <p className="row links">
      <Link to="/profil?onglet=recherche#ecole">{name}</Link>
    </p>
  );
}
