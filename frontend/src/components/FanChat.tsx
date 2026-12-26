"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { getToken } from "@/lib/auth";
import { ApiError, apiFetch, apiPaths, jsonRequest } from "@/lib/api";
import { useAuthUser } from "@/hooks/useAuthUser";
import type { ChatMessage } from "@/lib/types";

export function FanChat({
  matchId,
  messages,
}: {
  matchId: string;
  messages: ChatMessage[];
}) {
  const user = useAuthUser();
  const [message, setMessage] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<{
    message: string;
    token: string | null;
  } | null>(null);
  const listEnd = useRef<HTMLDivElement>(null);

  useEffect(() => {
    listEnd.current?.scrollIntoView?.({ behavior: "smooth", block: "nearest" });
  }, [messages]);

  async function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = message.trim();
    if (!trimmed || !user) {
      return;
    }
    const requestToken = getToken();
    setSending(true);
    setError(null);
    try {
      await apiFetch<ChatMessage>(
        apiPaths.chat(matchId),
        jsonRequest({ message: trimmed }),
      );
      setMessage("");
    } catch (sendError) {
      if (getToken() !== requestToken) {
        return;
      }
      setError({
        message:
          sendError instanceof ApiError
            ? sendError.message
            : "Your message could not be sent.",
        token: requestToken,
      });
    } finally {
      setSending(false);
    }
  }

  return (
    <section className="panel section-card chat-panel" aria-labelledby="chat-heading">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Match conversation</p>
          <h2 id="chat-heading">Fan chat</h2>
        </div>
        <span className="count-pill">Live</span>
      </div>
      <div className="chat-messages" aria-live="polite" aria-label="Recent fan messages">
        {messages.length === 0 ? (
          <p className="empty-state">
            {user?.role === "fan"
              ? "Be the first to start the conversation."
              : user?.role === "admin"
                ? "No fan messages yet."
                : "Log in to join the conversation."}
          </p>
        ) : (
          messages.slice(-30).map((item) => (
            <article className="chat-message" key={item.id}>
              <div className="chat-message-meta">
                <strong>{item.name}</strong>
                <time dateTime={item.created_at}>
                  {new Date(item.created_at).toLocaleTimeString([], {
                    hour: "2-digit",
                    minute: "2-digit",
                  })}
                </time>
              </div>
              <p>{item.message}</p>
            </article>
          ))
        )}
        <div ref={listEnd} />
      </div>
      {user?.role === "fan" ? (
        <form className="chat-form" onSubmit={sendMessage}>
          <label className="sr-only" htmlFor="chat-message">Write a message</label>
          <input
            id="chat-message"
            maxLength={500}
            value={message}
            onChange={(event) => setMessage(event.target.value)}
            placeholder="Say something about the match..."
            autoComplete="off"
          />
          <button
            className="button button-primary"
            disabled={sending || !message.trim()}
          >
            {sending ? "Sending..." : "Send"}
          </button>
        </form>
      ) : user?.role === "admin" ? (
        <p className="muted-copy chat-login">Chat posting is available to fan accounts.</p>
      ) : (
        <p className="muted-copy chat-login">
          <Link className="text-link" href="/login">Log in</Link> to post.
        </p>
      )}
      <p className="fine-print">Be kind. Messages are moderated and rate limited.</p>
      {error?.token === getToken() && (
        <p className="error-text" role="alert">{error.message}</p>
      )}
    </section>
  );
}
