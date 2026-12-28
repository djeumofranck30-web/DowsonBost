import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { get, post } from "../api/client";
import { closedPage, useClosedFeatures } from "../api/features";
import type { SupportCategory, SupportConversation, SupportMessage, SupportStatus } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Icon } from "../components/Icon";
import { replayTour } from "../components/Tour";
import { Alert, Button, Card, Field, Select, TextArea, TextInput } from "../components/ui";
import { celebrate } from "../lib/confetti";
import { formatDate } from "../lib/format";
import { findAnswers, HELP } from "../lib/help";
import { msg, t } from "../i18n";

const POLL_MS = 15000;

const CATEGORIES: Record<SupportCategory, string> = {
  account: msg("Compte et connexion"),
  cv: msg("CV et analyse"),
  offers: msg("Offres et candidatures"),
  organisation: msg("Entreprise ou école"),
  privacy: msg("Données personnelles"),
  bug: msg("Problème technique"),
  other: msg("Autre sujet"),
};
const STEPS: [SupportStatus, string][] = [
  ["open", msg("Envoyée")],
  ["progress", msg("Prise en charge")],
  ["answered", msg("Répondue")],
  ["resolved", msg("Réglée")],
];

const messageOf = (error: unknown) => (error instanceof Error ? error.message : "");

/** `tour`: false for the accounts without a guided tour. */
export function SupportPage({ tour = true }: { tour?: boolean }) {
  const { user } = useAuth();
  const conversations = useQuery({
    queryKey: ["support", "conversations"],
    queryFn: () =>
      get<{ conversations: SupportConversation[] }>("/api/support/conversations").then((r) => r.conversations),
    refetchInterval: POLL_MS,
  });
  const requests = conversations.data ?? [];
  // Undefined: nothing chosen yet, the latest request opens. Null: a new one is being written.
  const [selected, setSelected] = useState<number | null>();
  const openId = selected === undefined ? requests[0]?.id : selected;
  const current = requests.find((one) => one.id === openId);
  const [subject, setSubject] = useState("");
  const form = useRef<HTMLFormElement>(null);

  function write(about = "") {
    setSelected(null);
    if (about) setSubject(about);
    window.setTimeout(() => {
      form.current?.scrollIntoView?.({ behavior: "smooth", block: "center" });
      form.current?.querySelector("select")?.focus({ preventScroll: true });
    });
  }

  return (
    <div className="page">
      <h1 data-voice="title">{t("Support")}</h1>
      <p className="muted">{t("Cherchez une réponse, ou écrivez-nous : vous suivez votre demande jusqu'au bout.")}</p>
      <HelpAnswers kind={user?.account_type ?? "candidate"} onWrite={write} />
      <div className="support">
        <Card
          title={t("Mes demandes")}
          actions={
            <Button type="button" variant="secondary" onClick={() => write()}>
              {t("Nouvelle demande")}
            </Button>
          }
        >
          {conversations.isSuccess && !requests.length ? <p className="muted">{t("Aucune demande pour le moment.")}</p> : null}
          <ul className="conv-list">
            {requests.map((one) => (
              <li key={one.id}>
                <button
                  type="button"
                  className={`conv ${one.id === openId ? "conv-on" : ""}`}
                  aria-current={one.id === openId ? "true" : undefined}
                  onClick={() => setSelected(one.id)}
                >
                  <span className="conv-title">
                    <span className="conv-preview">{one.subject || one.last_body || t("Conversation")}</span>
                    {one.unread > 0 ? <span className="badge">{one.unread}</span> : null}
                  </span>
                  <span className="small conv-state">
                    <span className={`state state-${one.status}`}>{t(STEPS.find(([status]) => status === one.status)?.[1] ?? "")}</span>
                    <span className="muted">{formatDate(one.last_at || one.created_at, false)}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </Card>
        {current ? (
          <Request key={current.id} request={current} />
        ) : conversations.isLoading ? null : (
          <NewRequest form={form} subject={subject} onSubject={setSubject} onSent={setSelected} />
        )}
      </div>
      {tour ? (
        <div data-voice="tour">
          <Button type="button" variant="secondary" onClick={replayTour}>
            {t("Revoir la visite guidée")}
          </Button>
        </div>
      ) : null}
    </div>
  );
}

/** The usual questions, found while typing. */
function HelpAnswers({ kind, onWrite }: { kind: string; onWrite: (about: string) => void }) {
  const [typed, setTyped] = useState("");
  const closed = useClosedFeatures();
  const answers = findAnswers(HELP[kind] ?? HELP.candidate, typed, t);
  return (
    <Card title={t("Trouver une réponse")}>
      <div className="help-search">
        <Icon name="search" />
        <TextInput
          type="search"
          aria-label={t("Votre question")}
          placeholder={t("CV, alertes, mot de passe…")}
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
        />
      </div>
      <p className="sr-only" role="status">
        {typed.trim() ? t("Réponses trouvées : {count}", { count: answers.length }) : ""}
      </p>
      <div className="help-list">
        {answers.map((one) => (
          <details key={one.question} name="help">
            <summary>{t(one.question)}</summary>
            <div className="help-answer">
              <p>{t(one.answer)}</p>
              {closedPage(closed, one.to) ? null : <Link to={one.to}>{t(one.link)}</Link>}
            </div>
          </details>
        ))}
      </div>
      {answers.length ? null : (
        <div className="help-none">
          <p>{t("Pas de réponse toute prête. Écrivez-nous, votre question est déjà notée.")}</p>
          <Button type="button" onClick={() => onWrite(typed.trim())}>
            {t("Écrire à l'équipe")}
          </Button>
        </div>
      )}
    </Card>
  );
}

interface NewRequestProps {
  form: React.RefObject<HTMLFormElement | null>;
  subject: string;
  onSubject: (subject: string) => void;
  onSent: (id: number) => void;
}

function NewRequest({ form, subject, onSubject, onSent }: NewRequestProps) {
  const queryClient = useQueryClient();
  const [category, setCategory] = useState<SupportCategory | "">("");
  const [body, setBody] = useState("");
  const send = useMutation({
    mutationFn: () =>
      post<{ conversation: SupportConversation }>("/api/support/requests", { subject: subject.trim(), category, body: body.trim() }),
    onSuccess: async ({ conversation }) => {
      await queryClient.invalidateQueries({ queryKey: ["support", "conversations"] });
      onSubject("");
      onSent(conversation.id);
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    send.mutate();
  }

  return (
    <Card title={t("Nouvelle demande")}>
      <form ref={form} className="stack" data-voice="composer" onSubmit={onSubmit}>
        <Field label={t("Sujet")}>
          <Select required value={category} onChange={(event) => setCategory(event.target.value as SupportCategory)}>
            <option value="" disabled>
              {t("Choisissez un sujet")}
            </option>
            {Object.entries(CATEGORIES).map(([value, label]) => (
              <option key={value} value={value}>
                {t(label)}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={t("En quelques mots")}>
          <TextInput
            required
            maxLength={120}
            placeholder={t("Mon analyse ne démarre pas")}
            value={subject}
            onChange={(event) => onSubject(event.target.value)}
          />
        </Field>
        <Field label={t("Votre message")} hint={t("Dites-nous sur quelle page vous êtes, et ce qui s'affiche.")}>
          <TextArea required rows={5} maxLength={4000} value={body} onChange={(event) => setBody(event.target.value)} />
        </Field>
        <Alert>{messageOf(send.error)}</Alert>
        <div>
          <Button type="submit" busy={send.isPending}>
            {t("Envoyer ma demande")}
          </Button>
        </div>
      </form>
    </Card>
  );
}

function Request({ request }: { request: SupportConversation }) {
  const queryClient = useQueryClient();
  const thread = useQuery({
    queryKey: ["support", "messages", request.id],
    queryFn: () =>
      get<{ messages: SupportMessage[] }>(`/api/support/messages?conversation_id=${request.id}`).then((r) => r.messages),
    refetchInterval: POLL_MS,
  });

  // Opening a thread marks it read: refresh the unread badge.
  useEffect(() => {
    if (!thread.isSuccess) return;
    queryClient.invalidateQueries({ queryKey: ["workspace"] });
    queryClient.invalidateQueries({ queryKey: ["support", "conversations"] });
  }, [thread.isSuccess, thread.dataUpdatedAt, queryClient]);

  // Only the messages scroll, not the page.
  const chat = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (chat.current) chat.current.scrollTop = chat.current.scrollHeight;
  }, [thread.data?.length]);

  const [body, setBody] = useState("");
  const composer = useRef<HTMLFormElement>(null);
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["support"] });
  const send = useMutation({
    mutationFn: () => post("/api/support/messages", { body: body.trim(), conversation_id: request.id }),
    onSuccess: () => {
      setBody("");
      return refresh();
    },
  });
  const close = useMutation({
    mutationFn: (solved: boolean) => post(`/api/support/requests/${request.id}/solved`, { solved }),
    onSuccess: (_, solved) => {
      if (solved) celebrate();
      else composer.current?.querySelector("textarea")?.focus();
      return refresh();
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (body.trim()) send.mutate();
  }

  const step = STEPS.findIndex(([status]) => status === request.status);
  return (
    <Card title={request.subject || t("Conversation")}>
      <p className="muted small">
        {t("Demande n° {number}", { number: request.id })}
        {request.category ? ` · ${t(CATEGORIES[request.category])}` : ""}
      </p>
      <ol className="request-steps" aria-label={t("Suivi de la demande")}>
        {STEPS.map(([status, label], index) => (
          <li key={status} className={index <= step ? "done" : ""} aria-current={index === step ? "step" : undefined}>
            <span className="request-dot">{index <= step ? <Icon name="check" size={14} /> : null}</span>
            {t(label)}
          </li>
        ))}
      </ol>
      <div ref={chat} className="chat" role="log" tabIndex={0} aria-label={t("Messages")}>
        {(thread.data ?? []).map((m) => (
          <div key={m.id} className={`bubble ${m.sender_role === "user" ? "bubble-me" : "bubble-them"}`}>
            <p className="pre">{m.body}</p>
            <span className="small muted">
              {m.sender_role === "user" ? t("Vous") : t("Support")} · {formatDate(m.created_at)}
            </span>
          </div>
        ))}
      </div>
      {request.status === "answered" && request.last_role === "admin" ? (
        <div className="confirm request-close">
          <p>{t("Cette réponse règle-t-elle votre problème ?")}</p>
          <div className="row">
            <Button type="button" busy={close.isPending} onClick={() => close.mutate(true)}>
              {t("C'est réglé")}
            </Button>
            <Button type="button" variant="secondary" busy={close.isPending} onClick={() => close.mutate(false)}>
              {t("J'ai encore besoin d'aide")}
            </Button>
          </div>
        </div>
      ) : null}
      {request.status === "resolved" ? (
        <Alert kind="success">{t("Demande réglée. Un nouveau message la rouvre.")}</Alert>
      ) : null}
      <form ref={composer} className="stack composer" data-voice="composer" onSubmit={onSubmit}>
        <TextArea
          rows={3}
          aria-label={t("Votre message")}
          placeholder={t("Votre message")}
          maxLength={4000}
          value={body}
          onChange={(event) => setBody(event.target.value)}
        />
        <Alert>{messageOf(send.error) || messageOf(close.error)}</Alert>
        <div>
          <Button type="submit" busy={send.isPending} disabled={!body.trim()}>
            {t("Envoyer")}
          </Button>
        </div>
      </form>
    </Card>
  );
}
