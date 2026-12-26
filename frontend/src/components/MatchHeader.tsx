import type { Match } from "@/lib/types";
import type { ConnectionStatus } from "@/hooks/useWebSocket";

const connectionLabels: Record<ConnectionStatus, string> = {
  connecting: "Connecting",
  connected: "Live updates",
  reconnecting: "Reconnecting",
  disconnected: "Offline",
};

export function MatchHeader({
  match,
  connection,
}: {
  match: Match;
  connection: ConnectionStatus;
}) {
  return (
    <section className="match-hero">
      <div>
        <p className="eyebrow">Match centre · {match.id}</p>
        <h1 className="match-title">
          {match.home_team} <span>vs</span> {match.away_team}
        </h1>
        <p className="match-subtitle">
          Innings {match.score.innings} · {match.score.overs} overs
        </p>
      </div>
      <span
        className={`connection-pill ${connection === "connected" ? "is-live" : ""}`}
        role="status"
        aria-live="polite"
      >
        <span className="connection-dot" aria-hidden="true" />
        {connectionLabels[connection]}
      </span>
    </section>
  );
}
