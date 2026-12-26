"use client";

import { useState, type FormEvent } from "react";
import { ApiError, apiFetch, apiPaths, jsonRequest } from "@/lib/api";
import type { AskResponse } from "@/lib/types";

export function AskMatch({ matchId }: { matchId: string }) {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<AskResponse | null>(null);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function ask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = question.trim();
    if (!trimmed) {
      return;
    }
    setAsking(true);
    setError(null);
    setAnswer(null);
    try {
      const response = await apiFetch<AskResponse>(
        apiPaths.ask(matchId),
        jsonRequest({ question: trimmed }),
      );
      setAnswer(response);
    } catch (askError) {
      setError(
        askError instanceof ApiError
          ? askError.message
          : "The match could not answer right now.",
      );
    } finally {
      setAsking(false);
    }
  }

  return (
    <section className="panel section-card" aria-labelledby="ask-heading">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Facts from the scorecard</p>
          <h2 id="ask-heading">Ask the Match</h2>
        </div>
        <span className="ai-mark" aria-hidden="true">AI</span>
      </div>
      <p className="muted-copy">
        Ask about the score, run rate, overs, boundaries, or latest delivery.
      </p>
      <form className="ask-form" onSubmit={ask}>
        <label className="sr-only" htmlFor="match-question">Your question</label>
        <input
          id="match-question"
          maxLength={500}
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          placeholder="How many runs so far?"
        />
        <button
          className="button button-primary"
          disabled={asking || !question.trim()}
        >
          {asking ? "Checking..." : "Ask"}
        </button>
      </form>
      {answer && (
        <p
          className={`answer-box ${answer.available ? "" : "answer-unavailable"}`}
          role="status"
        >
          {answer.answer}
        </p>
      )}
      {error && <p className="error-text" role="alert">{error}</p>}
      <p className="fine-print">Answers are limited to information in stored match data.</p>
    </section>
  );
}
