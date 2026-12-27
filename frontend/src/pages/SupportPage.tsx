import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { get, post } from "../api/client";
import type { SupportConversation, SupportMessage } from "../api/types";
import { Empty } from "../components/Empty";
import { replayTour } from "../components/Tour";
import { Alert, Button, Card, TextArea } from "../components/ui";
import { formatDate } from "../lib/format";
import { t } from "../i18n";

const POLL_MS = 15000;

/** `tour`: false for the accounts without a guided tour. */
export function SupportPage({ tour = true }: { tour?: boolean }) {
  const queryClient = useQueryClient();
  const conversations = useQuery({
    queryKey: ["support", "conversations"],
    queryFn: () =>
      get<{ conversations: SupportConversation[] }>("/api/support/conversations").then((r) => r.conversations),
    refetchInterval: POLL_MS,
  });
  const [selected, setSelected] = useState<number | null>(null);
  const conversationId = selected ?? conversations.data?.[0]?.id ?? null;

  const thread = useQuery({
    queryKey: ["support", "messages", conversationId],
    queryFn: () =>
      get<{ messages: SupportMessage[] }>(
        `/api/support/messages${conversationId ? `?conversation_id=${conversationId}` : ""}`,
      ).then((r) => r.messages),
    enabled: conversations.isSuccess,
    refetchInterval: POLL_MS,
  });

  // Opening a thread marks it read: refresh the unread badge.
  useEffect(() => {
    if (!thread.isSuccess) return;
    queryClient.invalidateQueries({ queryKey: ["workspace"] });
    queryClient.invalidateQueries({ queryKey: ["support", "conversations"] });
  }, [thread.isSuccess, thread.dataUpdatedAt, queryClient]);

  const bottom = useRef<HTMLDivElement>(null);
  useEffect(() => {
    bottom.current?.scrollIntoView?.({ block: "end" });
  }, [thread.data?.length]);

  const [body, setBody] = useState("");
  const send = useMutation({
    mutationFn: () => post("/api/support/messages", { body: body.trim(), conversation_id: conversationId }),
    onSuccess: () => {
      setBody("");
      queryClient.invalidateQueries({ queryKey: ["support"] });
    },
  });
  const create = useMutation({
    mutationFn: () => post<{ conversation: SupportConversation }>("/api/support/conversations"),
    onSuccess: (res) => {
      setSelected(res.conversation.id);
      queryClient.invalidateQueries({ queryKey: ["support", "conversations"] });
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (body.trim()) send.mutate();
  }

  return (
    <div className="page">
      <h1 data-voice="title">{t("Support")}</h1>
      <p className="muted">{t("Une question, un blocage ? L'équipe vous répond ici.")}</p>
      {tour ? (
        <div data-voice="tour">
          <Button type="button" variant="secondary" onClick={replayTour}>
            {t("Revoir la visite guidée")}
          </Button>
        </div>
      ) : null}
      <div className="support">
        <Card
          title={t("Conversations")}
          actions={
            <Button type="button" variant="secondary" busy={create.isPending} onClick={() => create.mutate()}>
              {t("Nouvelle")}
            </Button>
          }
        >
          {(conversations.data ?? []).length === 0 ? <p className="muted">{t("Aucune conversation.")}</p> : null}
          <ul className="conv-list">
            {(conversations.data ?? []).map((c) => (
              <li key={c.id}>
                <button
                  type="button"
                  className={`conv ${c.id === conversationId ? "conv-on" : ""}`}
                  aria-current={c.id === conversationId ? "true" : undefined}
                  onClick={() => setSelected(c.id)}
                >
                  <span className="conv-title">
                    {formatDate(c.last_at || c.created_at, false)}
                    {c.unread > 0 ? <span className="badge">{c.unread}</span> : null}
                  </span>
                  <span className="muted small conv-preview">{c.last_body || t("Nouvelle conversation")}</span>
                </button>
              </li>
            ))}
          </ul>
        </Card>

        <Card title={t("Messages")}>
          <div className="chat" role="log" tabIndex={0} aria-label={t("Messages")}>
            {thread.data?.length === 0 ? (
              <Empty picture="messages" title={t("Écrivez votre premier message.")}>
                <p className="muted">{t("Dites-nous ce qui vous bloque, et sur quelle page.")}</p>
              </Empty>
            ) : null}
            {(thread.data ?? []).map((m) => (
              <div key={m.id} className={`bubble ${m.sender_role === "user" ? "bubble-me" : "bubble-them"}`}>
                <p className="pre">{m.body}</p>
                <span className="small muted">
                  {m.sender_role === "user" ? t("Vous") : t("Support")} · {formatDate(m.created_at)}
                </span>
              </div>
            ))}
            <div ref={bottom} />
          </div>
          <form className="stack composer" data-voice="composer" onSubmit={onSubmit}>
            <TextArea
              rows={3}
              aria-label={t("Votre message")}
              placeholder={t("Votre message")}
              maxLength={4000}
              value={body}
              onChange={(e) => setBody(e.target.value)}
            />
            <Alert>{send.error instanceof Error ? send.error.message : ""}</Alert>
            <div>
              <Button type="submit" busy={send.isPending} disabled={!body.trim()}>
                {t("Envoyer")}
              </Button>
            </div>
          </form>
        </Card>
      </div>
    </div>
  );
}
