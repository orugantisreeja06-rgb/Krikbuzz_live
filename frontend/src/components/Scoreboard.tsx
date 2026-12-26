import type { Match } from "@/lib/types";

export function Scoreboard({ match }: { match: Match }) {
  return (
    <section className="scoreboard panel" aria-labelledby="score-heading">
      <div className="score-main">
        <div>
          <h2 className="eyebrow" id="score-heading">
            Current score
          </h2>
          <p
            className="score-total"
            aria-label={`${match.score.runs} runs for ${match.score.wickets} wickets`}
          >
            {match.score.runs}
            <span>/{match.score.wickets}</span>
          </p>
          <p className="score-detail">
            {match.score.overs} overs <span>·</span> Innings{" "}
            {match.score.innings}
          </p>
        </div>
        <div className="run-rate-card">
          <span>Run rate</span>
          <strong>{match.score.run_rate.toFixed(2)}</strong>
        </div>
      </div>
      <div className="score-footer">
        <span>{match.home_team}</span>
        <span className="live-label">
          <span className="connection-dot" aria-hidden="true" />
          {match.status}
        </span>
      </div>
    </section>
  );
}
