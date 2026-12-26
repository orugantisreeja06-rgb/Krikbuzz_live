"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { apiFetch, apiPaths, jsonRequest, ApiError } from "@/lib/api";
import { useAuthUser } from "@/hooks/useAuthUser";
import type { Ball, Match, Prediction, PredictionBucket } from "@/lib/types";

const buckets: PredictionBucket[] = ["0-5", "6-10", "11+"];

export function PredictionPanel({
  match,
  balls,
}: {
  match: Match;
  balls: Ball[];
}) {
  const [bucket, setBucket] = useState<PredictionBucket>("0-5");
  const user = useAuthUser();
  const [prediction, setPrediction] = useState<Prediction | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [message, setMessage] = useState<{
    innings: number;
    over: number;
    text: string;
  } | null>(null);
  const [error, setError] = useState<{
    innings: number;
    over: number;
    text: string;
  } | null>(null);
  const latestBall = balls[balls.length - 1];
  const innings =
    latestBall && latestBall.innings === match.score.innings
      ? latestBall.innings
      : match.score.innings;
  const over =
    latestBall && latestBall.innings === innings
      ? latestBall.over_number + 1
      : 1;

  async function submitPrediction(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!user) {
      return;
    }
    setSubmitting(true);
    setError(null);
    setMessage(null);
    try {
      const saved = await apiFetch<Prediction>(
        apiPaths.predictions(match.id),
        jsonRequest({ innings, over, bucket }),
      );
      setPrediction(saved);
      setMessage({ innings, over, text: `Your pick for over ${over} is saved.` });
    } catch (submitError) {
      setError({
        innings,
        over,
        text:
          submitError instanceof ApiError
            ? submitError.message
            : "Your prediction could not be saved.",
      });
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="panel section-card" aria-labelledby="prediction-heading">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Play along</p>
          <h2 id="prediction-heading">Predict over {over}</h2>
        </div>
        <span className="count-pill">10 pts</span>
      </div>
      <p className="muted-copy">How many total runs will the over bring?</p>
      {prediction && prediction.innings === innings && prediction.over === over ? (
        <div className="success-note" role="status">
          Pick saved: <strong>{prediction.bucket}</strong>
        </div>
      ) : user?.role === "fan" ? (
        <form className="prediction-form" onSubmit={submitPrediction}>
          <fieldset disabled={submitting}>
            <legend className="sr-only">Choose a run range</legend>
            <div className="bucket-options">
              {buckets.map((choice) => (
                <label
                  className={`bucket-option ${bucket === choice ? "is-selected" : ""}`}
                  key={choice}
                >
                  <input
                    type="radio"
                    name="bucket"
                    value={choice}
                    checked={bucket === choice}
                    onChange={() => setBucket(choice)}
                  />
                  <span>{choice}</span>
                  <small>total</small>
                </label>
              ))}
            </div>
          </fieldset>
          <button className="button button-primary button-full" disabled={submitting}>
            {submitting ? "Saving..." : "Lock in prediction"}
          </button>
        </form>
      ) : user?.role === "admin" ? (
        <p className="muted-copy">Predictions are available to fan accounts.</p>
      ) : (
        <p className="muted-copy">
          <Link className="text-link" href="/login">
            Log in
          </Link>{" "}
          to make a prediction.
        </p>
      )}
      {message?.innings === innings && message.over === over && (
        <p className="success-text" role="status">{message.text}</p>
      )}
      {error?.innings === innings && error.over === over && (
        <p className="error-text" role="alert">{error.text}</p>
      )}
      <p className="fine-print">10 points for a match, 3 for an adjacent range.</p>
    </section>
  );
}
