import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { availabilityText } from "../api/background";
import { DIPLOMAS, LANGUAGE_NAMES, SEARCH_STATUSES, WORK_MODES, useCompanyHome, type CandidateCard, type CompanyOffer } from "../api/company";
import { post } from "../api/client";
import { useReadOnly } from "../auth/readOnly";
import { t } from "../i18n";
import { BackgroundView, hasBackground } from "./BackgroundView";
import { Collapse } from "./Collapse";
import { Empty } from "./Empty";
import { KeepInPool } from "./KeepInPool";
import { MatchSummary } from "./Match";
import { ScoreBadge } from "./Score";
import { useFormOptions } from "./SearchFields";
import { Alert, Button, Field, Select, TextArea } from "./ui";

/** Opens the conversation with a candidate, created the first time. */
export function WriteButton({ candidateId, offerId, label }: { candidateId: number; offerId?: number; label: string }) {
  const readOnly = useReadOnly();
  const navigate = useNavigate();
  const start = useMutation({
    mutationFn: () => post<{ id: number }>("/company/conversations", { candidate_id: candidateId, offer_id: offerId ?? null }),
    onSuccess: ({ id }) => navigate(`/messages?c=${id}`),
  });
  if (readOnly) return null;
  return (
    <>
      <Button type="button" className="btn btn-primary btn-small" busy={start.isPending} onClick={() => start.mutate()}>
        {label}
      </Button>
      <Alert>{start.error instanceof Error ? start.error.message : ""}</Alert>
    </>
  );
}

/** Asks the candidate to apply to an offer: they get the message and an e-mail. */
function InviteForm({ candidate, offers, onDone }: { candidate: CandidateCard; offers: CompanyOffer[]; onDone: (offerId: number) => void }) {
  const text = (offer: CompanyOffer) =>
    t("Bonjour {name}, votre profil correspond à notre offre « {title} ». Souhaitez-vous postuler ?", {
      name: candidate.name.split(" ")[0],
      title: offer.title,
    });
  const [offerId, setOfferId] = useState(offers[0].id);
  const [message, setMessage] = useState(() => text(offers[0]));
  const send = useMutation({
    mutationFn: () => post(`/company/candidates/${candidate.id}/invite`, { offer_id: offerId, message }),
    onSuccess: () => onDone(offerId),
  });
  return (
    <div className="confirm stack">
      {offers.length > 1 ? (
        <Field label={t("Pour quelle offre ?")}>
          <Select
            value={offerId}
            onChange={(e) => {
              const chosen = offers.find((offer) => offer.id === Number(e.target.value))!;
              const before = offers.find((offer) => offer.id === offerId)!;
              setOfferId(chosen.id);
              if (message === text(before)) setMessage(text(chosen)); // a rewritten message stays
            }}
          >
            {offers.map((offer) => (
              <option key={offer.id} value={offer.id}>
                {offer.title}
              </option>
            ))}
          </Select>
        </Field>
      ) : null}
      <Field label={t("Votre message")}>
        <TextArea rows={4} maxLength={4000} value={message} onChange={(e) => setMessage(e.target.value)} />
      </Field>
      <div>
        <Button type="button" busy={send.isPending} disabled={!message.trim()} onClick={() => send.mutate()}>
          {t("Envoyer l'invitation")}
        </Button>
      </div>
      <Alert>{send.error instanceof Error ? send.error.message : ""}</Alert>
    </div>
  );
}

interface ListProps {
  candidates: CandidateCard[];
  offerId?: number;
  /** Box to tick while several candidates are being chosen. */
  choice?: (candidate: CandidateCard) => ReactNode;
}

export function CandidateList({ candidates, offerId, choice }: ListProps) {
  if (candidates.length === 0) {
    return (
      <Empty picture="people" title={t("Aucun candidat trouvé.")}>
        <p className="muted">
          {t("Seuls ceux qui ont accepté d'être visibles apparaissent : essayez un score minimum plus bas ou moins de critères.")}
        </p>
      </Empty>
    );
  }
  return (
    <div className="jobs">
      {candidates.map((candidate) => (
        <Candidate key={candidate.id} candidate={candidate} offerId={offerId} choice={choice?.(candidate)} />
      ))}
    </div>
  );
}

function Candidate({ candidate, offerId, choice }: { candidate: CandidateCard; offerId?: number; choice?: ReactNode }) {
  const queryClient = useQueryClient();
  const levels = useFormOptions().data?.experience_levels ?? [];
  const [open, setOpen] = useState(false);
  const readOnly = useReadOnly();
  const [inviting, setInviting] = useState(false);
  const [sent, setSent] = useState<number[]>([]);
  const offers = (useCompanyHome().data?.offers ?? []).filter(
    (offer) => offer.status === "published" && !offer.expired && (!offerId || offer.id === offerId),
  );
  const invited = [...candidate.invited_offers, ...sent];
  const free = offers.filter((offer) => !invited.includes(offer.id) && !candidate.applied_offers.includes(offer.id));
  return (
    <article className="job">
      <div className="job-head">
        {choice}
        <ScoreBadge score={candidate.match.score} />
        <div className="job-main">
          <h3>
            {[candidate.name, candidate.title].filter(Boolean).join(" · ")}
            {SEARCH_STATUSES[candidate.search_status] ? <span className="tag">{t(SEARCH_STATUSES[candidate.search_status])}</span> : null}
          </h3>
          <p className="muted">
            {[
              levels.find((level) => level.value === candidate.experience_level)?.label,
              candidate.contract_types.map((contract) => t(contract)).join(", "),
              candidate.work_mode in WORK_MODES ? t(WORK_MODES[candidate.work_mode]) : "",
              candidate.diploma ? t(DIPLOMAS[candidate.diploma]) : "",
              candidate.places.map((place) => t(place)).join(", "),
              candidate.languages.map((name) => t(LANGUAGE_NAMES[name] ?? name)).join(", "),
              availabilityText(candidate.profile.available_from),
              candidate.profile.relocate ? t("Prêt à déménager") : "",
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
        </div>
      </div>
      <MatchSummary match={candidate.match} />
      {candidate.skills.length > 0 ? (
        <div className="chips">
          {candidate.skills.map((skill) => (
            <span className="tag tag-flat" key={skill}>
              {skill}
            </span>
          ))}
        </div>
      ) : null}
      <div className="row links">
        {hasBackground(candidate.profile) ? (
          <button type="button" className="link-button" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
            {open ? t("Masquer le profil") : t("Voir le profil")}
          </button>
        ) : null}
        <WriteButton
          candidateId={candidate.id}
          offerId={offerId}
          label={candidate.conversation_id || sent.length > 0 ? t("Reprendre la conversation") : t("Écrire")}
        />
        <KeepInPool candidateId={candidate.id} name={candidate.name} />
        {free.length > 0 && !readOnly ? (
          <Button type="button" className="btn btn-secondary btn-small" aria-expanded={inviting} onClick={() => setInviting((v) => !v)}>
            {inviting ? t("Annuler") : t("Inviter à postuler")}
          </Button>
        ) : null}
        {offers.some((offer) => candidate.applied_offers.includes(offer.id)) ? (
          <span className="tag">{t("A déjà postulé")}</span>
        ) : offers.some((offer) => invited.includes(offer.id)) ? (
          <span className="tag">{t("Déjà invité")}</span>
        ) : null}
      </div>
      {inviting && free.length > 0 ? (
        <InviteForm
          candidate={candidate}
          offers={free}
          onDone={(id) => {
            setSent((current) => [...current, id]);
            setInviting(false);
            queryClient.invalidateQueries({ queryKey: ["company", "candidates"] });
          }}
        />
      ) : null}
      <Collapse open={open}>
        <div className="detail stack">
          <BackgroundView value={candidate.profile} />
        </div>
      </Collapse>
    </article>
  );
}
