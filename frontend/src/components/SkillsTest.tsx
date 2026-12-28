import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { post, put } from "../api/client";
import type { MatchingOffer, TestState } from "../api/company";
import { t } from "../i18n";
import { Alert, Button, Checkbox, Field, Select, TextArea } from "./ui";

/** What the company asks when applying. */
export function QuestionFields({ questions, value, onChange }: { questions: NonNullable<MatchingOffer["questions"]>; value: Record<string, string>; onChange: (answers: Record<string, string>) => void }) {
  const set = (id: number, answer: string) => onChange({ ...value, [id]: answer });
  return (
    <>
      {questions.map((question) => {
        const answer = value[question.id] ?? "";
        const label = question.required ? question.text : t("{question} (facultatif)", { question: question.text });
        if (question.kind === "yesno") {
          return (
            <Field group label={label} key={question.id}>
              <div className="row">
                {(["yes", "no"] as const).map((one) => (
                  <label className="radio" key={one}>
                    <input type="radio" name={`question-${question.id}`} required={question.required} checked={answer === one} onChange={() => set(question.id, one)} />
                    <span>{one === "yes" ? t("Oui") : t("Non")}</span>
                  </label>
                ))}
              </div>
            </Field>
          );
        }
        return (
          <Field label={label} key={question.id}>
            {question.kind === "choice" ? (
              <Select required={question.required} value={answer} onChange={(e) => set(question.id, e.target.value)}>
                <option value="">{t("À choisir")}</option>
                {question.options.map((option) => (
                  <option key={option}>{option}</option>
                ))}
              </Select>
            ) : (
              <TextArea rows={2} required={question.required} maxLength={1000} value={answer} onChange={(e) => set(question.id, e.target.value)} />
            )}
          </Field>
        );
      })}
    </>
  );
}

interface Paper {
  questions: Array<{ text: string; options: string[] }>;
  answers: string[];
  /** Null without a limit. */
  seconds_left: number | null;
}

const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;

function Running({ offerId, paper, onDone }: { offerId: number; paper: Paper; onDone: () => void }) {
  const [answers, setAnswers] = useState(() => paper.questions.map((_, index) => paper.answers[index] ?? ""));
  const [at, setAt] = useState(0);
  const [end] = useState(() => (paper.seconds_left === null ? null : Date.now() + paper.seconds_left * 1000));
  const [left, setLeft] = useState(paper.seconds_left);
  const latest = useRef(answers);
  const save = useMutation({
    mutationFn: (done: boolean) => put(`/company-offers/${offerId}/test`, { answers: latest.current, done }),
    onSuccess: (_, done) => (done ? onDone() : undefined),
  });
  const { mutate } = save;
  useEffect(() => {
    if (end === null) return;
    const timer = setInterval(() => {
      const seconds = Math.max(0, Math.ceil((end - Date.now()) / 1000));
      setLeft(seconds);
      if (seconds > 0) return;
      clearInterval(timer);
      mutate(true);
    }, 500);
    return () => clearInterval(timer);
  }, [end, mutate]);
  const question = paper.questions[at];
  const missing = answers.filter((answer) => !answer).length;
  return (
    <div className="confirm stack">
      <p className="row">
        <strong>{t("Question {number} sur {total}", { number: at + 1, total: paper.questions.length })}</strong>
        {left === null ? null : (
          <span className={`tag ${left < 60 ? "tag-warn" : ""}`} role="timer">
            {t("Temps restant : {time}", { time: clock(left) })}
          </span>
        )}
      </p>
      <Field group label={question.text}>
        {question.options.map((option) => (
          <label className="radio" key={option}>
            <input
              type="radio"
              name={`test-${at}`}
              checked={answers[at] === option}
              onChange={() => {
                latest.current = answers.map((old, index) => (index === at ? option : old));
                setAnswers(latest.current);
                mutate(false); // kept if the page closes
              }}
            />
            <span>{option}</span>
          </label>
        ))}
      </Field>
      <Alert>{save.error instanceof Error ? save.error.message : ""}</Alert>
      <div className="row">
        {at > 0 ? (
          <Button type="button" variant="secondary" onClick={() => setAt(at - 1)}>
            {t("Question précédente")}
          </Button>
        ) : null}
        {at < paper.questions.length - 1 ? (
          <Button type="button" onClick={() => setAt(at + 1)}>
            {t("Question suivante")}
          </Button>
        ) : (
          <Button type="button" busy={save.isPending && save.variables} onClick={() => mutate(true)}>
            {missing ? t("Terminer sans répondre à {count} questions", { count: missing }) : t("Terminer le test")}
          </Button>
        )}
      </div>
    </div>
  );
}

/** Test of an offer, in « Candidatures » and just after applying. */
export function SkillsTest({ offerId, test, company }: { offerId: number; test: TestState | null | undefined; company: string }) {
  const queryClient = useQueryClient();
  const [ready, setReady] = useState(false);
  const [extra, setExtra] = useState(false);
  const start = useMutation({ mutationFn: () => post<Paper>(`/company-offers/${offerId}/test`, { extra_time: extra }) });
  const finished = () => {
    start.reset();
    setReady(false);
    for (const key of [["company-applications"], ["company-offers"]]) void queryClient.invalidateQueries({ queryKey: key });
  };
  if (!test) return null;
  if (start.data) return <Running offerId={offerId} paper={start.data} onDone={finished} />;
  if (test.status === "done") {
    return <p className="muted small">{t("Test terminé : {score} sur {total}. {company} voit ce résultat.", { score: test.score ?? 0, total: test.total, company })}</p>;
  }
  const intro = [
    t("{count} questions", { count: test.total }),
    test.minutes ? t("{count} minutes", { count: test.minutes }) : t("sans limite de temps"),
    t("une seule fois"),
  ].join(" · ");
  return (
    <div className="stack">
      {ready ? (
        <div className="confirm stack">
          <p>
            <strong>{intro}</strong>
          </p>
          <p>{t("Le temps continue si vous fermez la page. Installez-vous au calme, vos réponses sont gardées une par une. Le résultat aide l'entreprise à vous connaître : il ne vous refuse pas.")}</p>
          {test.minutes && test.status === "todo" ? (
            <Checkbox label={t("J'ai besoin d'un tiers de temps en plus (handicap, trouble dys…). L'entreprise ne le saura pas.")} checked={extra} onChange={(e) => setExtra(e.target.checked)} />
          ) : null}
          <div className="row">
            <Button type="button" busy={start.isPending} onClick={() => start.mutate()}>
              {t("Commencer")}
            </Button>
            <Button type="button" variant="secondary" onClick={() => setReady(false)}>
              {t("Plus tard")}
            </Button>
          </div>
        </div>
      ) : (
        <div className="row links">
          <Button type="button" className="btn btn-primary btn-small" onClick={() => (test.status === "started" ? start.mutate() : setReady(true))}>
            {test.status === "started" ? t("Reprendre le test") : t("Passer le test de compétences")}
          </Button>
          <span className="muted small">{intro}</span>
        </div>
      )}
      <Alert>{start.error instanceof Error ? start.error.message : ""}</Alert>
    </div>
  );
}
