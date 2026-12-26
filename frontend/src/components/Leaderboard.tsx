"use client";

import { useEffect, useState } from "react";
import { apiFetch, apiPaths } from "@/lib/api";
import type { LeaderboardEntry } from "@/lib/types";

export function Leaderboard({ matchId }: { matchId: string }) {
  const [entries, setEntries] = useState<LeaderboardEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const load = () => {
      apiFetch<LeaderboardEntry[]>(apiPaths.leaderboard(matchId))
        .then((result) => {
          if (active) {
            setEntries(result);
            setError(null);
          }
        })
        .catch((loadError: unknown) => {
          if (active) {
            setError(
              loadError instanceof Error
                ? loadError.message
                : "Leaderboard could not be loaded.",
            );
          }
        })
        .finally(() => {
          if (active) {
            setLoading(false);
          }
        });
    };
    load();
    const interval = window.setInterval(load, 10_000);
    return () => {
      active = false;
      window.clearInterval(interval);
    };
  }, [matchId]);

  return (
    <section className="panel section-card" aria-labelledby="leaderboard-heading">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Top fans</p>
          <h2 id="leaderboard-heading">Leaderboard</h2>
        </div>
      </div>
      {loading ? (
        <p className="empty-state" role="status">Loading leaderboard...</p>
      ) : error ? (
        <p className="error-text" role="alert">{error}</p>
      ) : entries.length === 0 ? (
        <p className="empty-state">Predictions and points will show up here.</p>
      ) : (
        <ol className="leaderboard-list">
          {entries.slice(0, 8).map((entry, index) => (
            <li key={entry.user_id}>
              <span className="leader-rank">{String(index + 1).padStart(2, "0")}</span>
              <span className="leader-name">{entry.name}</span>
              <strong>{entry.points} pts</strong>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
