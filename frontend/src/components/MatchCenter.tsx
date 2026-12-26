"use client";

import Link from "next/link";
import { AskMatch } from "@/components/AskMatch";
import { BallFeed } from "@/components/BallFeed";
import { Commentary } from "@/components/Commentary";
import { FanChat } from "@/components/FanChat";
import { Leaderboard } from "@/components/Leaderboard";
import { MatchHeader } from "@/components/MatchHeader";
import { PredictionPanel } from "@/components/PredictionPanel";
import { Scoreboard } from "@/components/Scoreboard";
import { useMatch } from "@/hooks/useMatch";

export function MatchCenter({ matchId }: { matchId: string }) {
  return <MatchContent key={matchId} matchId={matchId} />;
}

function MatchContent({ matchId }: { matchId: string }) {
  const { match, balls, chatMessages, loading, error, connection } =
    useMatch(matchId);

  if (loading) {
    return (
      <main className="page-shell">
        <div className="panel loading-panel" role="status">
          Connecting to the match centre...
        </div>
      </main>
    );
  }

  if (error || !match) {
    return (
      <main className="page-shell">
        <div className="panel error-panel">
          <p className="error-text" role="alert">{error ?? "Match not found."}</p>
          <Link className="text-link" href="/">Back to matches</Link>
        </div>
      </main>
    );
  }

  return (
    <main className="page-shell">
      <MatchHeader match={match} connection={connection} />
      <Scoreboard match={match} />
      <div className="match-layout">
        <div className="match-primary-column">
          <BallFeed balls={balls} />
          <Commentary balls={balls} />
          <AskMatch matchId={matchId} />
        </div>
        <aside className="match-side-column" aria-label="Match interaction">
          <PredictionPanel match={match} balls={balls} />
          <Leaderboard matchId={matchId} />
          <FanChat matchId={matchId} messages={chatMessages} />
        </aside>
      </div>
    </main>
  );
}
