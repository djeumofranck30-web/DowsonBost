import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { get, patch } from "../../api/client";
import { APPLICATION_STATUSES, LANGUAGE_NAMES, type ComparedCandidate, type Comparison, type MatchState } from "../../api/company";
import { useReadOnly } from "../../auth/readOnly";
import { WriteButton } from "../../components/CandidateList";
import { Icon, type IconName } from "../../components/Icon";
import { CRITERIA } from "../../components/Match";
import { ScoreBadge } from "../../components/Score";
import { Alert, Checkbox, Loading, Select } from "../../components/ui";
import { msg, t } from "../../i18n";
import { formatDate, formatMoment, scoreTone } from "../../lib/format";
import { useSlidingList } from "../../lib/motion";
import { LEAST_COMPARED } from "./CompareChoice";

const STATES: Record<MatchState, { icon: IconName; label: string }> = {
  yes: { icon: "check", label: msg("Oui") },
  no: { icon: "close", label: msg("Non trouvé") },
  unknown: { icon: "help", label: msg("À vérifier") },
};

const PARTS = { skills: msg("Compétences"), experience: msg("Expérience"), title: msg("Métier"), location: msg("Localisation") };

const GROUPS = {
  skill: msg("Compétences obligatoires"),
  plus: msg("Atouts"),
  criterion: msg("Vos autres critères"),
  language: msg("Langues"),
  certification: msg("Certifications et permis"),
};

interface Line {
  key: string;
  label: string;
  cells: ReactNode[];
  /** What is compared, to tell the lines that differ. */
  values: Array<string | number>;
}

function State({ state }: { state: MatchState }) {
  const { icon, label } = STATES[state];
  return (
    <span className={`state state-${state}`}>
      <Icon name={icon} size={18} />
      {t(label)}
    </span>
  );
}

function Part({ value }: { value: number }) {
  return (
    <span className="compare-part">
      <strong>{value}</strong>
      <span className="meter" aria-hidden="true">
        <span className={`meter-fill score-${scoreTone(value)}`} style={{ width: `${value}%` }} />
      </span>
    </span>
  );
}

function interviewText({ interview }: ComparedCandidate): string {
  if (interview?.status === "accepted" && interview.starts_at) return formatMoment(interview.starts_at);
  return interview?.status === "proposed" ? t("Proposé, sans réponse") : t("Aucun");
}

function testText({ test }: ComparedCandidate): string {
  if (!test) return t("Pas de test");
  return test.status === "done" ? t("{score} sur {total}", { score: test.score ?? 0, total: test.total }) : t("Pas encore passé");
}

/** Every line of the table, by group. A group without a line is left out. */
function linesOf({ candidates, criteria, answers }: Comparison): Array<{ title: string; lines: Line[] }> {
  const label = (kind: keyof typeof GROUPS, name: string) =>
    kind === "criterion" ? t(CRITERIA[name] ?? name) : kind === "language" ? t(LANGUAGE_NAMES[name] ?? name) : name;
  const read = (kind: string, answer: string) => (!answer ? t("Pas de réponse") : kind !== "yesno" ? answer : answer === "yes" ? t("Oui") : t("Non"));
  const text = (key: string, name: string, values: string[]): Line => ({ key, label: name, cells: values, values });
  const parts = Object.entries(PARTS).filter(([part]) => candidates.some((one) => one.parts[part] !== undefined));
  return [
    {
      title: t("Détail du score"),
      lines: parts.map(([part, name]) => {
        const values = candidates.map((one) => Math.round(one.parts[part] ?? 0));
        return { key: `part-${part}`, label: t(name), values, cells: values.map((value, index) => <Part key={index} value={value} />) };
      }),
    },
    ...Object.entries(GROUPS).map(([kind, title]) => ({
      title: t(title),
      lines: criteria
        .filter((one) => one.kind === kind)
        .map((one) => ({
          key: `${kind}-${one.name}`,
          label: label(one.kind, one.name),
          values: one.states,
          cells: one.states.map((state, index) => <State key={index} state={state} />),
        })),
    })),
    {
      title: t("Réponses aux questions"),
      lines: answers.map((question, index) => ({
        key: `answer-${index}`,
        label: t(question.text),
        values: question.answers.map((one) => one?.answer ?? ""),
        cells: question.answers.map((one, place) => (
          <span key={place}>
            {one ? read(question.kind, one.answer) : t("Question non posée")}
            {one?.ok === false ? <span className="tag tag-warn tag-flat">{t("À vérifier")}</span> : null}
          </span>
        )),
      })),
    },
    {
      title: t("Suite du recrutement"),
      lines: [
        ...(candidates.some((one) => one.test) ? [text("test", t("Test de compétences"), candidates.map(testText))] : []),
        text("interview", t("Entretien"), candidates.map(interviewText)),
        text("date", t("Candidature reçue"), candidates.map((one) => formatDate(one.created_at, false))),
      ],
    },
  ].filter((group) => group.lines.length > 0);
}

function CandidateHead({ candidate, name, met, asked, onRemove }: { candidate: ComparedCandidate; name: string; met: number; asked: number; onRemove?: () => void }) {
  const queryClient = useQueryClient();
  const readOnly = useReadOnly();
  const change = useMutation({
    mutationFn: (status: string) => patch(`/company/applications/${candidate.id}`, { status }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["company"] }),
  });
  return (
    <div className="compare-head">
      {onRemove ? (
        <button type="button" className="compare-remove" aria-label={t("Retirer {name} de la comparaison", { name })} onClick={onRemove}>
          <Icon name="close" size={16} />
        </button>
      ) : null}
      <ScoreBadge score={candidate.score} />
      <span className="compare-name">{name}</span>
      {asked ? <span className="muted small">{t("{count} critères remplis sur {total}", { count: met, total: asked })}</span> : null}
      <Select
        aria-label={t("Statut de {name}", { name })}
        value={candidate.status}
        disabled={change.isPending || readOnly}
        onChange={(e) => change.mutate(e.target.value)}
      >
        {Object.entries(APPLICATION_STATUSES).map(([status, label]) => (
          <option key={status} value={status}>
            {t(label)}
          </option>
        ))}
      </Select>
      <Alert>{change.error instanceof Error ? change.error.message : ""}</Alert>
    </div>
  );
}

/** Two to four applications of one offer, side by side. The site names no winner. */
export function ComparePage() {
  const { id } = useParams();
  const [params, setParams] = useSearchParams();
  const [onlyDifferences, setOnlyDifferences] = useState(false);
  const [hideNames, setHideNames] = useState(false);
  const ids = params.getAll("ids").filter((one) => /^\d+$/.test(one));
  const rows = useSlidingList<HTMLTableSectionElement>();
  const { data, error } = useQuery({
    queryKey: ["company", "compare", id, ids],
    queryFn: () => get<Comparison>(`/company/offers/${id}/compare?${ids.map((one) => `ids=${one}`).join("&")}`),
    placeholderData: keepPreviousData, // one candidate less: the table stays on the screen
  });
  const back = <Link to={`/offres/${id}`}>{t("Revenir aux candidatures")}</Link>;
  if (error || !data) {
    return (
      <div className="page">
        {back}
        <h1>{t("Comparer les candidatures")}</h1>
        {error ? <Alert>{error instanceof Error ? error.message : t("Chargement impossible.")}</Alert> : <Loading />}
      </div>
    );
  }

  const { candidates } = data;
  const names = candidates.map((one, index) => (hideNames ? t("Candidature {letter}", { letter: "ABCD"[index] }) : one.name));
  const differs = (line: Line) => new Set(line.values).size > 1;
  const all = linesOf(data);
  const shown = all.map((group) => ({ ...group, lines: onlyDifferences ? group.lines.filter(differs) : group.lines })).filter((group) => group.lines.length > 0);
  const hidden = all.reduce((sum, group) => sum + group.lines.filter((line) => !differs(line)).length, 0);
  const remove = (one: ComparedCandidate) =>
    setParams({ ids: candidates.filter((other) => other.id !== one.id).map((other) => String(other.id)) }, { replace: true });
  return (
    <div className="page">
      {back}
      <h1>{t("Comparer les candidatures")}</h1>
      <p className="muted">
        {t("Chaque CV est lu avec les mêmes critères : les vôtres. Le site ne désigne aucun gagnant, la décision vous appartient.")}
      </p>
      <div className="row compare-tools">
        <div className="switch" role="group" aria-label={t("Lignes affichées")}>
          <button type="button" aria-pressed={!onlyDifferences} onClick={() => setOnlyDifferences(false)}>
            {t("Tout voir")}
          </button>
          <button type="button" aria-pressed={onlyDifferences} onClick={() => setOnlyDifferences(true)}>
            {t("Seulement les différences")}
          </button>
        </div>
        <Checkbox label={t("Masquer les noms, pour juger sur les compétences")} checked={hideNames} onChange={(e) => setHideNames(e.target.checked)} />
      </div>
      <div className="compare-box" role="region" aria-label={t("Tableau de comparaison")} tabIndex={0}>
        <table className="compare" style={{ "--columns": candidates.length } as React.CSSProperties}>
          <thead>
            <tr>
              <td className="compare-corner" />
              {candidates.map((one, index) => {
                const states = data.criteria.filter((line) => line.kind !== "plus").map((line) => line.states[index]);
                return (
                  <th scope="col" key={one.id}>
                    <CandidateHead
                      candidate={one}
                      name={names[index]}
                      met={states.filter((state) => state === "yes").length}
                      asked={states.length}
                      onRemove={candidates.length > LEAST_COMPARED ? () => remove(one) : undefined}
                    />
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody ref={rows}>
            {shown.flatMap((group) => [
              <tr key={group.title} data-key={group.title} className="compare-group">
                <th scope="colgroup" colSpan={candidates.length + 1}>
                  {group.title}
                </th>
              </tr>,
              ...group.lines.map((line) => (
                <tr key={line.key} data-key={line.key} className={differs(line) ? "compare-differs" : undefined}>
                  <th scope="row">{line.label}</th>
                  {line.cells.map((cell, index) => (
                    <td key={candidates[index].id}>{cell}</td>
                  ))}
                </tr>
              )),
            ])}
          </tbody>
          <tfoot>
            <tr>
              <td className="compare-corner" />
              {candidates.map((one) => (
                <td key={one.id}>
                  <WriteButton candidateId={one.candidate_id} offerId={one.offer_id} label={t("Écrire")} />
                </td>
              ))}
            </tr>
          </tfoot>
        </table>
      </div>
      {onlyDifferences && hidden ? <p className="muted small">{t("Lignes identiques masquées : {count}", { count: hidden })}</p> : null}
      <p className="muted small">
        {t("« Non trouvé » veut dire que le CV ne le montre pas. Le candidat le possède peut-être : posez-lui la question avant de l'écarter.")}
      </p>
    </div>
  );
}
