import { useMutation } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { DIPLOMAS, LANGUAGE_NAMES, WORK_MODES, type CandidateCard } from "../api/company";
import { post } from "../api/client";
import { t } from "../i18n";
import { MatchSummary } from "./Match";
import { ScoreBadge } from "./Score";
import { useFormOptions } from "./SearchFields";
import { Alert, Button } from "./ui";

/** Opens the conversation with a candidate, created the first time. */
export function WriteButton({ candidateId, offerId, label }: { candidateId: number; offerId?: number; label: string }) {
  const navigate = useNavigate();
  const start = useMutation({
    mutationFn: () => post<{ id: number }>("/company/conversations", { candidate_id: candidateId, offer_id: offerId ?? null }),
    onSuccess: ({ id }) => navigate(`/messages?c=${id}`),
  });
  return (
    <>
      <Button type="button" className="btn btn-primary btn-small" busy={start.isPending} onClick={() => start.mutate()}>
        {label}
      </Button>
      <Alert>{start.error instanceof Error ? start.error.message : ""}</Alert>
    </>
  );
}

export function CandidateList({ candidates, offerId }: { candidates: CandidateCard[]; offerId?: number }) {
  const levels = useFormOptions().data?.experience_levels ?? [];
  if (candidates.length === 0) {
    return (
      <p className="muted">
        {t("Aucun candidat trouvé. Seuls ceux qui ont accepté d'être visibles apparaissent : essayez un score minimum plus bas ou moins de critères.")}
      </p>
    );
  }
  return (
    <div className="jobs">
      {candidates.map((candidate) => (
        <article className="job" key={candidate.id}>
          <div className="job-head">
            <ScoreBadge score={candidate.match.score} />
            <div className="job-main">
              <h3>
                {candidate.name} · {candidate.title}
              </h3>
              <p className="muted">
                {[
                  levels.find((level) => level.value === candidate.experience_level)?.label,
                  t(candidate.contract_type),
                  candidate.work_mode in WORK_MODES ? t(WORK_MODES[candidate.work_mode]) : "",
                  candidate.diploma ? t(DIPLOMAS[candidate.diploma]) : "",
                  candidate.places.map((place) => t(place)).join(", "),
                  candidate.languages.map((name) => t(LANGUAGE_NAMES[name] ?? name)).join(", "),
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
            <WriteButton
              candidateId={candidate.id}
              offerId={offerId}
              label={candidate.conversation_id ? t("Reprendre la conversation") : t("Écrire")}
            />
          </div>
        </article>
      ))}
    </div>
  );
}
