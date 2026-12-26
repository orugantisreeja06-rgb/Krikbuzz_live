"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch, apiPaths } from "@/lib/api";
import type { InningsSummary as InningsSummaryData } from "@/lib/types";

export function InningsSummary({ matchId }: { matchId: string }) {
  const [summaries, setSummaries] = useState<InningsSummaryData[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const activeRef = useRef(false);

  const loadSummaries = useCallback(
    async () => {
      try {
        const result = await apiFetch<InningsSummaryData[]>(
          apiPaths.inningsSummaries(matchId),
        );
        if (!activeRef.current) {
          return;
        }
        setSummaries(result);
        setError(null);
      } catch (loadError) {
        if (activeRef.current) {
          setError(
            loadError instanceof Error
              ? loadError.message
              : "Innings summaries could not be loaded.",
          );
        }
      } finally {
        if (activeRef.current) {
          setLoading(false);
        }
      }
    },
    [matchId],
  );

  useEffect(() => {
    activeRef.current = true;
    const initialLoad = window.setTimeout(() => void loadSummaries(), 0);
    const interval = window.setInterval(() => void loadSummaries(), 10_000);
    return () => {
      activeRef.current = false;
      window.clearTimeout(initialLoad);
      window.clearInterval(interval);
    };
  }, [loadSummaries]);

  return (
    <section
      className="panel section-card innings-summary"
      aria-labelledby="innings-summary-heading"
    >
      <div className="section-heading">
        <div>
          <p className="eyebrow">Key moments</p>
          <h2 id="innings-summary-heading">Innings summary</h2>
        </div>
      </div>
      {loading ? (
        <p className="empty-state" role="status">Loading innings summaries...</p>
      ) : error ? (
        <div className="error-panel">
          <p className="error-text" role="alert">{error}</p>
          <button
            className="button button-secondary"
            type="button"
            onClick={() => {
              setLoading(true);
              void loadSummaries();
            }}
          >
            Try again
          </button>
        </div>
      ) : summaries.length === 0 ? (
        <p className="empty-state">
          No completed innings summary is available yet.
        </p>
      ) : (
        <div className="innings-summary-list">
          {summaries.map((summary) => (
            <article
              className="innings-summary-entry"
              key={`${summary.match_id}-${summary.innings}`}
              aria-busy={summary.status === "generating"}
            >
              <h3>Innings {summary.innings}</h3>
              {summary.status === "generating" ? (
                <p className="empty-state" role="status">
                  Generating three grounded highlights...
                </p>
              ) : summary.status === "unavailable" ? (
                <p className="muted-copy">
                  A summary is unavailable because the stored data did not
                  support three distinct highlights.
                </p>
              ) : summary.status === "error" ? (
                <p className="error-text" role="alert">
                  The summary could not be generated. Its stored delivery data
                  is unchanged.
                </p>
              ) : (
                <ol className="innings-summary-highlights">
                  {(summary.highlights ?? []).map((highlight, index) => (
                    <li key={`${index}-${highlight}`}>{highlight}</li>
                  ))}
                </ol>
              )}
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
