import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import type { ChatMessage, Conversation } from "../api/company";
import { get, post, put } from "../api/client";
import { t } from "../i18n";
import { useReadOnly } from "../auth/readOnly";
import { formatDate } from "../lib/format";
import { Empty } from "./Empty";
import { ReadyReplies } from "./ReadyReplies";
import { ReportButton } from "./ReportButton";
import { Alert, Button, Card, TextArea } from "./ui";

const POLL_MS = 10000;

/** Conversations between companies and candidates, seen from either side. */
export function Chat({ side }: { side: ChatMessage["sender"] }) {
  const base = side === "company" ? "/company/conversations" : "/me/company-conversations";
  const queryClient = useQueryClient();
  const [params, setParams] = useSearchParams();
  const conversations = useQuery({
    queryKey: ["chat", "list"],
    queryFn: () => get<{ conversations: Conversation[] }>(base).then((r) => r.conversations),
    refetchInterval: POLL_MS,
  });
  const list = conversations.data ?? [];
  const asked = Number(params.get("c"));
  const current = list.find((c) => c.id === asked) ?? list[0];

  const thread = useQuery({
    queryKey: ["chat", "messages", current?.id],
    queryFn: () => get<{ messages: ChatMessage[] }>(`${base}/${current?.id}`).then((r) => r.messages),
    enabled: Boolean(current),
    refetchInterval: POLL_MS,
  });
  const messages = thread.data ?? [];

  // Opening a conversation marks it read: refresh the unread badges.
  useEffect(() => {
    if (!messages.length) return;
    queryClient.invalidateQueries({ queryKey: ["chat", "list"] });
    queryClient.invalidateQueries({ queryKey: side === "company" ? ["company", "home"] : ["workspace"] });
  }, [current?.id, messages.length, side, queryClient]);

  const bottom = useRef<HTMLDivElement>(null);
  useEffect(() => {
    bottom.current?.scrollIntoView?.({ block: "nearest" });
  }, [current?.id, messages.length]);

  const [body, setBody] = useState("");
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["chat"] });
  const send = useMutation({
    mutationFn: (text: string) => post(`${base}/${current?.id}`, { body: text }),
    onMutate: () => setBody(""),
    onSuccess: refresh,
    onError: (_, text) => setBody((typed) => typed || text), // nothing is lost
  });
  const block = useMutation({
    mutationFn: (blocked: boolean) => put(`${base}/${current?.id}/block`, { blocked }),
    onSuccess: refresh,
  });

  const readOnly = useReadOnly();

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (body.trim()) send.mutate(body.trim());
  }

  if (conversations.isLoading) return <p className="muted">{t("Chargement…")}</p>;
  if (conversations.error) {
    return <Alert>{conversations.error instanceof Error ? conversations.error.message : ""}</Alert>;
  }
  if (!current) {
    return (
      <Card voice="empty">
        {side === "company" ? (
          <Empty picture="messages" title={t("Aucune conversation pour le moment.")}>
            <p className="muted">{t("Écrivez à un candidat depuis une offre ou depuis la recherche.")}</p>
            <Link className="btn btn-primary" to="/candidats">
              {t("Rechercher des candidats")}
            </Link>
          </Empty>
        ) : (
          <Empty picture="messages" title={t("Aucun message pour le moment.")}>
            <p className="muted">{t("Les entreprises vous écrivent ici quand vous acceptez d'être visible ou quand vous postulez.")}</p>
            <Link className="btn btn-primary" to="/offres">
              {t("Offres des entreprises")}
            </Link>
          </Empty>
        )}
      </Card>
    );
  }
  const error = send.error ?? block.error ?? thread.error;
  return (
    <div className="support">
      <Card title={t("Conversations")} voice="conversations">
        <ul className="conv-list">
          {list.map((c) => (
            <li key={c.id}>
              <button
                type="button"
                className={`conv ${c.id === current.id ? "conv-on" : ""}`}
                aria-current={c.id === current.id ? "true" : undefined}
                onClick={() => {
                  setBody("");
                  setParams({ c: String(c.id) });
                }}
              >
                <span className="conv-title">
                  {c.name}
                  {c.unread > 0 ? <span className="badge">{c.unread}</span> : null}
                </span>
                <span className="muted small conv-preview">{c.last_body || t("Nouvelle conversation")}</span>
              </button>
            </li>
          ))}
        </ul>
      </Card>

      <Card
        title={current.name}
        actions={
          side === "candidate" ? (
            <button type="button" className="link-button" disabled={block.isPending} onClick={() => block.mutate(!current.blocked)}>
              {current.blocked ? t("Débloquer") : t("Bloquer")}
            </button>
          ) : null
        }
      >
        {current.offer_id ? (
          <p className="small">
            <Link to={`/offres/${current.offer_id}`}>{t("Offre : {title}", { title: current.offer_title })}</Link>
          </p>
        ) : null}
        <div className="chat" role="log" tabIndex={0} aria-label={t("Messages")}>
          {messages.length === 0 && !thread.isLoading ? <Empty picture="messages" title={t("Écrivez votre premier message.")} /> : null}
          {messages.map((m) => (
            <div key={m.id} className={`bubble ${m.sender === side ? "bubble-me" : "bubble-them"}`}>
              <p className="pre">{m.body}</p>
              <span className="small muted">
                {m.sender !== side ? current.name : m.mine === false ? m.author || t("Votre entreprise") : t("Vous")} · {formatDate(m.created_at)}
              </span>
              {m.sender === side || m.removed ? null : <ReportButton kind="message" id={m.id} />}
            </div>
          ))}
          {send.isPending && send.variables ? (
            <div className="bubble bubble-me bubble-sending">
              <p className="pre">{send.variables}</p>
              <span className="small muted">{t("Envoi…")}</span>
            </div>
          ) : null}
          <div ref={bottom} />
        </div>
        <Alert>{error instanceof Error ? error.message : ""}</Alert>
        {current.blocked ? (
          <p className="muted">{t("Cette conversation est bloquée.")}</p>
        ) : side === "company" && readOnly ? null : (
          <form className="stack composer" data-voice="composer" onSubmit={onSubmit}>
            {side === "company" ? <ReadyReplies key={current.id} candidate={current.name} text={body} onPick={setBody} /> : null}
            <TextArea
              rows={3}
              aria-label={t("Votre message")}
              placeholder={t("Votre message")}
              maxLength={4000}
              value={body}
              onChange={(e) => setBody(e.target.value)}
            />
            <div>
              <Button type="submit" busy={send.isPending} disabled={!body.trim()}>
                {t("Envoyer")}
              </Button>
            </div>
          </form>
        )}
      </Card>
    </div>
  );
}

export function MessagesPage({ side }: { side: ChatMessage["sender"] }) {
  return (
    <div className="page">
      <h1>{t("Messages")}</h1>
      <Chat side={side} />
    </div>
  );
}
