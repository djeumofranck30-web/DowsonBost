import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { del, get, post, put } from "../../api/client";
import { companyPath, TEAM_ROLES, useCompanyHome, type CompanyHome, type Team, type TeamRole } from "../../api/company";
import type { User } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { CompanyLogo } from "../../components/OfferImage";
import { Alert, Button, Card, Checkbox, Field, Select, TextInput } from "../../components/ui";
import { t } from "../../i18n";

const TEAM = ["company", "team"];
const message = (error: unknown) => (error instanceof Error ? error.message : "");

type Access = { role: TeamRole; offers: number[] };

/** What a colleague opens: everything, some offers, or nothing to change. */
function AccessFields({ value, onChange }: { value: Access; onChange: (access: Access) => void }) {
  const offers = (useCompanyHome().data?.offers ?? []).filter((offer) => offer.status !== "removed");
  const what: Record<string, string> = {
    full: t("Toutes les offres, les candidatures, les messages et le vivier."),
    offers: t("Seulement les offres que vous choisissez, et celles que cette personne crée."),
    read: t("Voit tout, sans pouvoir répondre ni modifier."),
  };
  return (
    <>
      <Field label={t("Droits")} hint={what[value.role]}>
        <Select value={value.role} onChange={(e) => onChange({ ...value, role: e.target.value as TeamRole })}>
          {Object.entries(TEAM_ROLES).map(([role, label]) => (
            <option key={role} value={role}>
              {t(label)}
            </option>
          ))}
        </Select>
      </Field>
      {value.role === "offers" ? (
        <Field group label={t("Offres confiées")}>
          {offers.length ? (
            offers.map((offer) => (
              <Checkbox
                key={offer.id}
                label={offer.title}
                checked={value.offers.includes(offer.id)}
                onChange={(e) => onChange({ ...value, offers: e.target.checked ? [...value.offers, offer.id] : value.offers.filter((id) => id !== offer.id) })}
              />
            ))
          ) : (
            <p className="muted small">{t("Aucune offre pour le moment.")}</p>
          )}
        </Field>
      ) : null}
    </>
  );
}

function RoleForm({ member, onDone }: { member: Team["members"][number]; onDone: () => void }) {
  const queryClient = useQueryClient();
  const [access, setAccess] = useState<Access>({ role: member.role ?? "full", offers: member.offers ?? [] });
  const save = useMutation({
    mutationFn: () => put(`/company/team/${member.id}`, access),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: TEAM });
      onDone();
    },
  });
  return (
    <div className="confirm stack">
      <AccessFields value={access} onChange={setAccess} />
      <Alert>{message(save.error)}</Alert>
      <div className="row">
        <Button type="button" busy={save.isPending} onClick={() => save.mutate()}>
          {t("Enregistrer")}
        </Button>
        <Button type="button" variant="secondary" onClick={onDone}>
          {t("Annuler")}
        </Button>
      </div>
    </div>
  );
}

function MemberRow({ member, removable, me }: { member: Team["members"][number]; removable: boolean; me: boolean }) {
  const queryClient = useQueryClient();
  const [asking, setAsking] = useState(false);
  const [changing, setChanging] = useState(false);
  const remove = useMutation({
    mutationFn: () => del(`/company/team/${member.id}`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["company"] }),
  });
  return (
    <li className="app-row">
      <div className="app-main">
        <h3>
          {member.full_name}
          {me ? ` (${t("vous")})` : ""} <span className="tag">{member.owner ? t("Responsable") : t(TEAM_ROLES[(member.role ?? "full") as keyof typeof TEAM_ROLES])}</span>
        </h3>
        <p className="muted small">
          {member.email}
          {member.role === "offers" ? ` · ${t("offres confiées : {count}", { count: member.offers?.length ?? 0 })}` : ""}
        </p>
        {changing ? <RoleForm member={member} onDone={() => setChanging(false)} /> : null}
        {asking ? (
          <div className="stack">
            <p>{t("Son compte sera fermé tout de suite. Ses offres, ses notes et ses messages restent, sans son nom.")}</p>
            <Alert>{message(remove.error)}</Alert>
            <div className="row">
              <Button type="button" variant="danger" busy={remove.isPending} onClick={() => remove.mutate()}>
                {t("Retirer de l'équipe")}
              </Button>
              <Button type="button" variant="secondary" onClick={() => setAsking(false)}>
                {t("Annuler")}
              </Button>
            </div>
          </div>
        ) : null}
      </div>
      {removable && !asking && !changing ? (
        <div className="row links">
          <button type="button" className="link-button" aria-label={t("Changer les droits de {name}", { name: member.full_name })} onClick={() => setChanging(true)}>
            {t("Changer les droits")}
          </button>
          <button type="button" className="link-button" aria-label={t("Retirer {name}", { name: member.full_name })} onClick={() => setAsking(true)}>
            {t("Retirer")}
          </button>
        </div>
      ) : null}
    </li>
  );
}

/** Colleagues who recruit for the company. Its owner invites and removes them. */
export function TeamCard({ owner, approved }: { owner: boolean; approved: boolean }) {
  const queryClient = useQueryClient();
  const { user } = useAuth();
  const { data, error } = useQuery({ queryKey: TEAM, queryFn: () => get<Team>("/company/team") });
  const [email, setEmail] = useState("");
  const [access, setAccess] = useState<Access>({ role: "full", offers: [] });
  const refresh = () => queryClient.invalidateQueries({ queryKey: TEAM });
  const invite = useMutation({
    mutationFn: (body: Partial<Access> & { email: string }) => post<{ link: string }>("/company/team/invitations", body),
    onSuccess: () => {
      setEmail("");
      return refresh();
    },
  });
  const cancel = useMutation({ mutationFn: (id: number) => del(`/company/team/invitations/${id}`), onSuccess: refresh });

  function submit(event: FormEvent) {
    event.preventDefault();
    invite.mutate({ email: email.trim(), ...access });
  }

  return (
    <Card title={t("Mon équipe")}>
      <div className="stack">
        <p className="muted small">
          {t("Chaque recruteur a son propre accès, avec les droits que vous choisissez.")}{" "}
          {t("Le responsable gère aussi l'équipe, la page publique et les informations de l'entreprise.")}
        </p>
        <Alert>{message(error)}</Alert>
        <ul className="team">
          {data?.members.map((member) => (
            <MemberRow key={member.id} member={member} me={member.id === user?.id} removable={owner && !member.owner} />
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
                  <button type="button" className="link-button" disabled={invite.isPending} onClick={() => invite.mutate({ email: invitation.email, role: invitation.role })}>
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
          <form className="stack" onSubmit={submit}>
            <Field
              label={t("E-mail de votre collègue")}
              hint={t("Votre collègue reçoit un lien personnel, valable 7 jours, pour choisir son mot de passe. Son adresse ne doit pas déjà servir à un compte DowsonBost.")}
            >
              <TextInput type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </Field>
            <AccessFields value={access} onChange={setAccess} />
            <div>
              <Button type="submit" busy={invite.isPending}>
                {t("Inviter")}
              </Button>
            </div>
          </form>
        ) : null}
        {owner && !approved ? <p>{t("Vous pourrez inviter vos collègues dès que votre compte sera validé.")}</p> : null}
        <Alert>{message(invite.error ?? cancel.error)}</Alert>
        {invite.data?.link ? (
          <Alert kind="info">
            {t("Le site n'envoie pas d'e-mails pour le moment. Donnez ce lien à votre collègue :")} <span className="team-link">{invite.data.link}</span>
          </Alert>
        ) : (
          <Alert kind="success">{invite.isSuccess ? t("Invitation envoyée à {email}.", { email: invite.variables.email }) : ""}</Alert>
        )}
      </div>
    </Card>
  );
}

/** Account of a recruiter who was invited: their name, and who to ask for the rest. */
export function RecruiterCard({ company }: { company: CompanyHome["company"] }) {
  const queryClient = useQueryClient();
  const { user, setUser } = useAuth();
  const [name, setName] = useState(user?.full_name ?? "");
  const save = useMutation({
    mutationFn: () => put("/company/me", { full_name: name }),
    onSuccess: async () => {
      setUser(await get<User>("/users/me"));
      await queryClient.invalidateQueries({ queryKey: TEAM });
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate();
  }

  return (
    <Card title={company.name}>
      <div className="stack">
        <div className="logo-editor">
          <CompanyLogo company={company} size={64} />
          <p>{t("Pour modifier la page publique ou les informations de l'entreprise, demandez à {name}.", { name: company.contact_name })}</p>
        </div>
        <div>
          <Link className="btn btn-secondary" to={companyPath({ id: company.user_id, name: company.name })}>
            {t("Voir la page publique")}
          </Link>
        </div>
        <form className="stack" onSubmit={submit}>
          <Field label={t("Votre nom complet")} hint={t("Vos collègues le voient à côté de vos notes et de vos messages.")}>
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
      </div>
    </Card>
  );
}
