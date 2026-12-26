import Link from "next/link";
import { MatchDashboard } from "@/components/MatchDashboard";

export default function HomePage() {
  return (
    <>
      <main className="home-shell">
        <section className="home-hero">
          <div className="home-hero-copy">
            <p className="eyebrow">The game, as it happens</p>
            <h1>Every ball tells a story.</h1>
            <p>
              Follow the live score, make your call on the next over, and share
              the moment with fans.
            </p>
            <div className="hero-actions">
              <Link className="button button-primary" href="/match/demo">
                Open live match
              </Link>
              <Link className="button button-ghost" href="/signup">
                Join the crowd
              </Link>
            </div>
          </div>
          <div className="hero-score-card" aria-label="Krikbuzz Live match centre">
            <div className="hero-score-top">
              <span className="live-label">
                <span className="connection-dot" aria-hidden="true" />
                LIVE DEMO
              </span>
              <span>CRICKET / T20</span>
            </div>
            <div className="hero-teams">
              <span>HOME XI</span>
              <strong>VS</strong>
              <span>AWAY XI</span>
            </div>
            <div className="hero-score-bottom">
              <span>Ball-by-ball</span>
              <span>Always on</span>
            </div>
          </div>
        </section>
        <MatchDashboard />
      </main>
    </>
  );
}
