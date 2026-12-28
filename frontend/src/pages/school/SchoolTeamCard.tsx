import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { del, get, post, put } from "../../api/client";
import type { Team } from "../../api/company";
import type { User } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { Alert, Button, Card, Field, TextInput } from "../../components/ui";
import { t } from "../../i18n";

const TEAM = ["school", "team"];
const message = (error: unknown) => (error instanceof Error ? error.message : "");

/** The account that created the school alone manages its details, its link and its team. */
export const isSchoolOwner = (user: User | null) => user?.school_id === undefined || user.school_id === user.id;

/** Advisers of the school. Each one has their own account. */
export function SchoolTeamCard({ approved }: { approved: boolean }) {
  const queryClient = useQueryClient();
  const { user } = useAuth();
  const owner = isSchoolOwner(user);
  const { data, error } = useQuery({ queryKey: TEAM, queryFn: () => get<Team>("/school/team") });
  const [email, setEmail] = useState("");
  const [asking, setAsking] = useState(0);
  const refresh = () => queryClient.invalidateQueries({ queryKey: TEAM });
  const invite = useMutation({
    mutationFn: (address: string) => post<{ link: string }>("/school/team/invitations", { email: address }),
    onSuccess: () => {
      setEmail("");
      return refresh();
    },
  });
  const cancel = useMutation({ mutationFn: (id: number) => del(`/school/team/invitations/${id}`), onSuccess: refresh });
  const remove = useMutation({ mutationFn: (id: number) => del(`/school/team/${id}`), onSuccess: refresh });
  return (
    <Card title={t("Conseillers de l'école")}>
      <div className="stack">
        <p className="muted small">{t("Chaque conseiller a son propre accès : élèves, groupes, suivi, offres et rencontres. Le responsable gère aussi l'équipe, le lien d'invitation et les informations de l'école.")}</p>
        <ul className="team">
          {data?.members.map((member) => (
            <li className="app-row" key={member.id}>
              <div className="app-main">
                <h3>
                  {member.full_name}
                  {member.id === user?.id ? ` (${t("vous")})` : ""} <span className="tag">{member.owner ? t("Responsable") : t("Conseiller")}</span>
                </h3>
                <p className="muted small">{member.email}</p>
                {asking === member.id ? (
                  <div className="confirm stack">
                    <p>{t("Son compte sera fermé tout de suite. Ses notes restent, sans son nom.")}</p>
                    <div className="row">
                      <Button type="button" variant="danger" busy={remove.isPending} onClick={() => remove.mutate(member.id)}>
                        {t("Retirer de l'équipe")}
                      </Button>
                      <Button type="button" variant="secondary" onClick={() => setAsking(0)}>
                        {t("Annuler")}
                      </Button>
                    </div>
                  </div>
                ) : null}
              </div>
              {owner && !member.owner && asking !== member.id ? (
                <button type="button" className="link-button" aria-label={t("Retirer {name}", { name: member.full_name })} onClick={() => setAsking(member.id)}>
                  {t("Retirer")}
                </button>
              ) : null}
            </li>
          ))}
          {data?.invitations.map((invitation) => (
            <li className="app-row" key={`i${invitation.id}`}>
              <div className="app-main">
                <h3>
                  {invitation.email} <span className="tag tag-warn">{invitation.expired ? t("Invitation expirée") : t("Invitation envoyée")}</span>
                </h3>
              </div>
              {owner ? (
                <div className="row links">
                  <button type="button" className="link-button" disabled={invite.isPending} onClick={() => invite.mutate(invitation.email)}>
                    {t("Renvoyer")}
                  </button>
                  <button type="button" className="link-button" disabled={cancel.isPending} onClick={() => cancel.mutate(invitation.id)}>
                    {t("Annuler l'invitation")}
                  </button>
                </div>
              ) : null}
            </li>
          ))}
        </ul>
        {owner && approved ? (
          <form
            className="stack"
            onSubmit={(event: FormEvent) => {
              event.preventDefault();
              invite.mutate(email.trim());
            }}
          >
            <Field
              label={t("E-mail de votre collègue")}
              hint={t("Votre collègue reçoit un lien personnel, valable 7 jours, pour choisir son mot de passe. Son adresse ne doit pas déjà servir à un compte DowsonBost.")}
            >
              <TextInput type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </Field>
            <div>
              <Button type="submit" busy={invite.isPending}>
                {t("Inviter")}
              </Button>
            </div>
          </form>
        ) : null}
        <Alert>{message(error ?? invite.error ?? cancel.error ?? remove.error)}</Alert>
        {invite.data?.link ? (
          <Alert kind="info">
            {t("Le site n'envoie pas d'e-mails pour le moment. Donnez ce lien à votre collègue :")} <span className="team-link">{invite.data.link}</span>
          </Alert>
        ) : (
          <Alert kind="success">{invite.isSuccess ? t("Invitation envoyée à {email}.", { email: invite.variables }) : ""}</Alert>
        )}
      </div>
    </Card>
  );
}

/** Account of an adviser who was invited: only their name is theirs to change. */
export function AdviserCard({ school }: { school: string }) {
  const { user, setUser } = useAuth();
  const queryClient = useQueryClient();
  const [name, setName] = useState(user?.full_name ?? "");
  const save = useMutation({
    mutationFn: () => put("/school/me", { full_name: name }),
    onSuccess: async () => {
      setUser(await get<User>("/users/me"));
      await queryClient.invalidateQueries({ queryKey: TEAM });
    },
  });
  return (
    <Card title={school}>
      <form
        className="stack"
        onSubmit={(event: FormEvent) => {
          event.preventDefault();
          save.mutate();
        }}
      >
        <Field label={t("Votre nom complet")} hint={t("Les élèves que vous suivez le voient à côté de vos notes.")}>
          <TextInput required minLength={2} autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Alert>{message(save.error)}</Alert>
        <Alert kind="success">{save.isSuccess ? t("Informations enregistrées.") : ""}</Alert>
        <div>
          <Button type="submit" busy={save.isPending}>
            {t("Enregistrer")}
          </Button>
        </div>
      </form>
    </Card>
  );
}
