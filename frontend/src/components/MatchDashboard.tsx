"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { apiFetch, apiPaths } from "@/lib/api";
import type { Match } from "@/lib/types";

export function MatchDashboard() {
  const [matches, setMatches] = useState<Match[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadMatches = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await apiFetch<Match[]>(apiPaths.matches);
      setMatches(result);
    } catch (loadError) {
      setError(
        loadError instanceof Error
          ? loadError.message
          : "Matches could not be loaded.",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    const refreshOnReconnect = () => void loadMatches();
    apiFetch<Match[]>(apiPaths.matches)
      .then((result) => {
        if (active) {
          setMatches(result);
        }
      })
      .catch((loadError: unknown) => {
        if (active) {
          setError(
            loadError instanceof Error
              ? loadError.message
              : "Matches could not be loaded.",
          );
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });
    window.addEventListener("online", refreshOnReconnect);
    return () => {
      active = false;
      window.removeEventListener("online", refreshOnReconnect);
    };
  }, [loadMatches]);

  return (
    <section className="home-match-section" aria-labelledby="matches-heading">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Follow the action</p>
          <h2 id="matches-heading">Live matches</h2>
        </div>
      </div>
      {loading ? (
        <div className="panel empty-state" role="status">Loading matches...</div>
      ) : error ? (
        <div className="panel error-panel">
          <p className="error-text" role="alert">{error}</p>
          <button className="button button-secondary" onClick={() => void loadMatches()}>
            Try again
          </button>
        </div>
      ) : matches.length === 0 ? (
        <div className="panel empty-state">There are no matches to show yet.</div>
      ) : (
        <div className="match-card-grid">
          {matches.map((match) => (
            <Link
              href={`/match/${encodeURIComponent(match.id)}`}
              className="match-card panel"
              key={match.id}
            >
              <div className="match-card-top">
                <span className="live-label">
                  <span className="connection-dot" aria-hidden="true" />
                  {match.status}
                </span>
                <span className="match-id">Match {match.id}</span>
              </div>
              <h3>{match.home_team} <span>vs</span> {match.away_team}</h3>
              <div className="match-card-score">
                <strong>{match.score.runs}/{match.score.wickets}</strong>
                <span>{match.score.overs} overs</span>
              </div>
              <span className="text-link">Open match centre</span>
            </Link>
          ))}
        </div>
      )}
    </section>
  );
}
