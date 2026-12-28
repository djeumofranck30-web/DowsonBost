import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { get, post } from "../api/client";
import type { Practice, PracticeLine } from "../api/practice";
import { Icon } from "../components/Icon";
import { ScoreBadge } from "../components/Score";
import { Alert, Button, Card, Loading, TextArea } from "../components/ui";
import { LANGUAGES, t, type Language } from "../i18n";
import { celebrate } from "../lib/confetti";
import { agree, canListen, hasAgreed, listen, staysOnDevice, type ListeningProblem } from "../voice/listening";
import { useStartPractice } from "./PracticePage";

/** What a recruiter expects for one answer. */
const GOOD_LENGTH = 120;

const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;

/** Answers being written, kept in this tab if the page is loaded again. */
function useDraft(id: number, count: number) {
  const key = `dowsonbost.practice.${id}`;
  const [answers, setAnswers] = useState<string[]>(() => {
    try {
      const kept = JSON.parse(sessionStorage.getItem(key) ?? "null") as string[] | null;
      if (kept?.length === count) return kept;
    } catch {
      // Unreadable: start again.
    }
    return Array.from({ length: count }, () => "");
  });
  useEffect(() => sessionStorage.setItem(key, JSON.stringify(answers)), [key, answers]);
  return [answers, setAnswers, () => sessionStorage.removeItem(key)] as const;
}

/** Reads the question with a voice of the device itself, when it has one in this language. */
function useReader(language: string) {
  const [voice, setVoice] = useState<SpeechSynthesisVoice>();
  const [reading, setReading] = useState(false);
  useEffect(() => {
    const speech = window.speechSynthesis;
    if (!speech) return;
    const find = () => setVoice(speech.getVoices().find((found) => found.localService && found.lang.toLowerCase().startsWith(language)));
    find();
    speech.addEventListener?.("voiceschanged", find);
    return () => {
      speech.removeEventListener?.("voiceschanged", find);
      speech.cancel();
    };
  }, [language]);
  const stop = () => window.speechSynthesis?.cancel();
  function read(text: string) {
    stop();
    const said = new SpeechSynthesisUtterance(text);
    said.voice = voice!;
    said.lang = voice!.lang;
    said.onstart = () => setReading(true);
    said.onend = said.onerror = () => setReading(false);
    window.speechSynthesis.speak(said);
  }
  return { able: Boolean(voice), reading, read, stop };
}

/** Speaks an answer of up to three minutes. The words are added to what is already written. */
function useDictation(language: string, onWords: (words: string) => void) {
  const spoken = LANGUAGES.find(({ value }) => value === language)?.value as Language | undefined;
  const [listening, setListening] = useState(false);
  const [warning, setWarning] = useState(false);
  const [problem, setProblem] = useState<ListeningProblem>();
  const close = useRef<() => void>(undefined);
  const stop = () => {
    close.current?.();
    close.current = undefined;
    setListening(false);
  };
  useEffect(() => () => close.current?.(), []);
  async function start() {
    const local = await staysOnDevice(spoken!);
    if (!local && !hasAgreed()) return setWarning(true);
    setWarning(false);
    setProblem(undefined);
    setListening(true);
    close.current = listen(
      spoken!,
      local,
      {
        onWords,
        onDone: ([words]) => {
          onWords(words);
          setListening(false);
        },
        onProblem: (found) => {
          setListening(false);
          setProblem(found);
        },
      },
      true,
    );
  }
  return { able: canListen() && Boolean(spoken), listening, warning, problem, start, stop, refuse: () => setWarning(false) };
}

function Recruiter({ speaking }: { speaking: boolean }) {
  return (
    <svg className={`recruiter ${speaking ? "recruiter-speaking" : ""}`} viewBox="0 0 120 120" aria-hidden="true">
      <circle cx="60" cy="60" r="58" className="recruiter-back" />
      <path d="M22 112c3-24 19-34 38-34s35 10 38 34" className="recruiter-suit" />
      <path d="M52 78l8 12 8-12" className="recruiter-shirt" />
      <circle cx="60" cy="50" r="22" className="recruiter-face" />
      <path d="M38 48c0-18 10-25 22-25s22 7 22 25c-5-3-8-8-9-13-8 5-22 6-28 4-2 4-4 7-7 9z" className="recruiter-hair" />
      <circle cx="52" cy="51" r="2.400" className="recruiter-eye" />
      <circle cx="68" cy="51" r="2.400" className="recruiter-eye" />
      <ellipse cx="60" cy="61" rx="6" ry="1.600" className="recruiter-mouth" />
    </svg>
  );
}

function Run({ practice }: { practice: Practice }) {
  const queryClient = useQueryClient();
  const { questions } = practice;
  const [answers, setAnswers, forgetDraft] = useDraft(practice.id, questions.length);
  const [at, setAt] = useState(0);
  const [seconds, setSeconds] = useState(0);
  const [hint, setHint] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const reader = useReader(practice.language);
  const before = useRef("");
  const write = (text: string) => setAnswers((all) => all.map((answer, index) => (index === at ? text : answer)));
  const mic = useDictation(practice.language, (words) => write([before.current, words].filter(Boolean).join(" ")));
  const review = useMutation({
    mutationFn: () => post<Practice>(`/me/interview-practices/${practice.id}/review`, { answers }),
    onSuccess: (done) => {
      forgetDraft();
      const best = queryClient.getQueryData<PracticeLine[]>(["practices"])?.filter((line) => line.source === done.source && line.title === done.title)[0]?.score;
      if ((done.score ?? 0) >= 75 || (best != null && (done.score ?? 0) > best)) celebrate();
      queryClient.setQueryData(["practice", practice.id], done);
      queryClient.invalidateQueries({ queryKey: ["practices"] });
    },
  });
  useEffect(() => {
    const timer = setInterval(() => setSeconds((spent) => spent + 1), 1000);
    return () => clearInterval(timer);
  }, [at]);

  function go(next: number) {
    mic.stop();
    reader.stop();
    setHint(false);
    setSeconds(0);
    setAt(next);
    heading.current?.focus();
  }
  const last = at === questions.length - 1;
  const left = answers.filter((answer) => !answer.trim()).length;
  const problems: Record<ListeningProblem, string> = {
    blocked: t("Le micro est bloqué. Autorisez-le dans votre navigateur, ou écrivez votre réponse."),
    silence: t("Je n'ai rien entendu. Appuyez sur le micro et parlez."),
    failed: t("L'écoute n'a pas fonctionné. Réessayez, ou écrivez votre réponse."),
  };

  if (review.isPending) {
    return (
      <Card>
        <div className="practice-wait" role="status">
          <Recruiter speaking />
          <p>
            <strong>{t("Le recruteur relit vos réponses…")}</strong>
          </p>
          <p className="muted">{t("Une demi-minute environ. Gardez cette page ouverte.")}</p>
        </div>
      </Card>
    );
  }
  return (
    <section className="card stack practice" aria-label={t("Simulation d'entretien")}>
      <div className="practice-top">
        <ol className="practice-dots" aria-label={t("Question {number} sur {total}", { number: at + 1, total: questions.length })}>
          {questions.map((_, index) => (
            <li key={index} className={index === at ? "dot-now" : answers[index].trim() ? "dot-done" : ""} aria-hidden="true" />
          ))}
        </ol>
        <span className={`practice-clock ${seconds > GOOD_LENGTH ? "practice-long" : ""}`} aria-hidden="true">
          <Icon name="clock" size={18} /> {clock(seconds)}
        </span>
      </div>
      <div className="practice-question" key={at}>
        <Recruiter speaking={reader.reading} />
        <div className="practice-bubble">
          <h2 ref={heading} tabIndex={-1}>
            {questions[at].question}
          </h2>
          <div className="row links">
            {reader.able ? (
              <button type="button" className="link-button" onClick={() => (reader.reading ? reader.stop() : reader.read(questions[at].question))}>
                {reader.reading ? t("Arrêter la lecture") : t("Écouter la question")}
              </button>
            ) : null}
            {questions[at].advice ? (
              <button type="button" className="link-button" aria-expanded={hint} onClick={() => setHint(!hint)}>
                {hint ? t("Masquer l'indice") : t("Voir un indice")}
              </button>
            ) : null}
          </div>
          {hint ? <p className="muted small practice-hint">{questions[at].advice}</p> : null}
        </div>
      </div>
      <label className="field">
        <span className="field-label">{t("Votre réponse")}</span>
        <TextArea
          rows={6}
          maxLength={3000}
          placeholder={t("Répondez comme devant un recruteur : une situation vécue, ce que vous avez fait, le résultat.")}
          value={answers[at]}
          readOnly={mic.listening}
          onChange={(e) => write(e.target.value)}
        />
      </label>
      {mic.warning ? (
        <div className="confirm stack">
          <p>
            {t("Votre navigateur va transformer votre voix en texte. Il peut envoyer le son à son éditeur, par exemple Google, Apple ou Microsoft. DowsonBost ne reçoit pas le son et ne le garde pas.")}{" "}
            <Link to="/confidentialite">{t("En savoir plus")}</Link>
          </p>
          <div className="row">
            <Button
              type="button"
              onClick={() => {
                agree();
                before.current = answers[at].trim();
                void mic.start();
              }}
            >
              {t("J'accepte et je parle")}
            </Button>
            <Button type="button" variant="secondary" onClick={mic.refuse}>
              {t("Je préfère écrire")}
            </Button>
          </div>
        </div>
      ) : null}
      {mic.problem ? <Alert kind="info">{problems[mic.problem]}</Alert> : null}
      <div className="row practice-actions">
        {mic.able ? (
          <button
            type="button"
            className={`btn btn-secondary practice-mic ${mic.listening ? "mic-on" : ""}`}
            onClick={() => {
              if (mic.listening) return mic.stop();
              reader.stop();
              before.current = answers[at].trim();
              void mic.start();
            }}
          >
            <Icon name={mic.listening ? "stop" : "mic"} />
            {mic.listening ? t("J'ai fini de parler") : t("Répondre à voix haute")}
          </button>
        ) : null}
        <span className="practice-next">
          {at ? (
            <Button type="button" variant="secondary" onClick={() => go(at - 1)}>
              {t("Question précédente")}
            </Button>
          ) : null}
          {last ? (
            <Button
              type="button"
              disabled={left === questions.length}
              onClick={() => {
                mic.stop();
                reader.stop();
                review.mutate();
              }}
            >
              {t("Terminer et voir mes conseils")}
            </Button>
          ) : (
            <Button type="button" onClick={() => go(at + 1)}>
              {answers[at].trim() ? t("Question suivante") : t("Passer cette question")}
            </Button>
          )}
        </span>
      </div>
      {last && left > 0 && left < questions.length ? <p className="muted small">{t("Questions sans réponse : {count}. Elles comptent zéro dans la note.", { count: left })}</p> : null}
      <Alert>{review.error instanceof Error ? review.error.message : ""}</Alert>
    </section>
  );
}

function Marks({ mark }: { mark: number }) {
  return (
    <span className="marks" role="img" aria-label={t("{mark} sur 5", { mark })}>
      {Array.from({ length: 5 }, (_, index) => (
        <i key={index} className={index < mark ? "mark-on" : ""} style={{ animationDelay: `${index * 80}ms` }} />
      ))}
    </span>
  );
}

function Review({ practice }: { practice: Practice }) {
  const start = useStartPractice();
  const review = practice.review!;
  const score = practice.score ?? 0;
  const lines = useQuery({ queryKey: ["practices"], queryFn: () => get<{ practices: PracticeLine[] }>("/me/interview-practices").then((r) => r.practices) }).data ?? [];
  const same = lines.filter((line) => line.source === practice.source && line.title === practice.title).reverse();
  const place = same.findIndex((line) => line.id === practice.id);
  const earlier = place > 0 ? same[place - 1].score : null;
  const [kind, number] = practice.source.split(":");
  const other = kind === "result" ? { result_id: Number(number) } : kind === "offer" ? { offer_id: Number(number) } : { title: practice.title };
  return (
    <>
      <Card>
        <div className="practice-result">
          <ScoreBadge score={score} />
          <div>
            <h2>{score >= 75 ? t("Très bonne préparation.") : score >= 50 ? t("Vous êtes sur la bonne voie.") : t("Un bon début, continuons.")}</h2>
            {review.summary ? <p>{review.summary}</p> : null}
            {earlier != null && earlier !== score ? (
              <p className={score > earlier ? "practice-up" : "muted"}>
                {score > earlier ? t("+{count} points depuis la dernière fois", { count: score - earlier }) : t("La dernière fois : {score} sur 100", { score: earlier })}
              </p>
            ) : null}
          </div>
        </div>
        {same.length > 1 ? (
          <div className="practice-bars" role="img" aria-label={t("Vos notes, de la première à la dernière : {scores}", { scores: same.map((line) => line.score).join(", ") })}>
            {same.slice(-10).map((line, index) => (
              <span key={line.id} className={line.id === practice.id ? "bar-now" : ""} style={{ height: `${Math.max(6, line.score ?? 0)}%`, animationDelay: `${index * 70}ms` }} />
            ))}
          </div>
        ) : null}
        {review.priorities.length ? (
          <div>
            <h3>{t("À travailler en premier")}</h3>
            <ul>
              {review.priorities.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </div>
        ) : null}
        <div className="row">
          <Button type="button" busy={start.isPending} onClick={() => start.mutate({ again: practice.id })}>
            {t("Refaire les mêmes questions")}
          </Button>
          <Button type="button" variant="secondary" disabled={start.isPending} onClick={() => start.mutate(other)}>
            {t("Essayer d'autres questions")}
          </Button>
        </div>
        <Alert>{start.error instanceof Error ? start.error.message : ""}</Alert>
      </Card>
      {practice.questions.map((item, index) => {
        const { mark, good, advice, better } = review.answers[index];
        return (
          <section className="card stack" key={index}>
            <header className="practice-top">
              <h2>{item.question}</h2>
              <Marks mark={mark} />
            </header>
            <p className={practice.answers[index] ? "practice-said" : "muted"}>{practice.answers[index] || t("Vous n'avez pas répondu à cette question.")}</p>
            {good ? (
              <p className="practice-good">
                <Icon name="check" size={18} /> {good}
              </p>
            ) : null}
            {advice ? (
              <p className="practice-advice">
                <Icon name="trend" size={18} /> {advice}
              </p>
            ) : null}
            {better || item.answer ? (
              <details>
                <summary>{t("Une réponse plus convaincante")}</summary>
                <p>{better || item.answer}</p>
              </details>
            ) : null}
          </section>
        );
      })}
      <p className="muted small">{t("Ces conseils viennent d'une intelligence artificielle : gardez ce qui vous ressemble. Ils portent sur vos réponses, pas sur votre valeur, et aucune entreprise ne les lit.")}</p>
    </>
  );
}

/** One simulation: the questions, then the review once every answer was read. */
export function PracticeRunPage() {
  const id = Number(useParams().id) || 0;
  const { data, error } = useQuery({ queryKey: ["practice", id], queryFn: () => get<Practice>(`/me/interview-practices/${id}`), staleTime: Infinity });
  return (
    <div className="page">
      <Link to="/simulation">{t("Simulation d'entretien")}</Link>
      <h1>{data ? [data.title, data.company].filter(Boolean).join(" · ") || t("Entretien") : t("Entretien")}</h1>
      <Alert>{error instanceof Error ? error.message : ""}</Alert>
      {data ? data.review ? <Review key={`review-${id}`} practice={data} /> : <Run key={id} practice={data} /> : error ? null : <Loading />}
    </div>
  );
}
