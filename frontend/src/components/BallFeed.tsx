import type { Ball } from "@/lib/types";

function ballLabel(ball: Ball): string {
  if (ball.wickets > 0) {
    return "W";
  }
  if (ball.delivery_type === "wide") {
    return `Wd +${ball.extras}`;
  }
  if (ball.delivery_type === "no_ball") {
    return `Nb +${ball.total_runs}`;
  }
  if (ball.delivery_type === "bye" || ball.delivery_type === "leg_bye") {
    return `${ball.delivery_type === "bye" ? "B" : "Lb"} +${ball.extras}`;
  }
  return String(ball.total_runs);
}

export function BallFeed({ balls }: { balls: Ball[] }) {
  const recentBalls = balls.slice(-18).reverse();

  return (
    <section className="panel section-card" aria-labelledby="feed-heading">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Delivery by delivery</p>
          <h2 id="feed-heading">Ball feed</h2>
        </div>
        <span className="count-pill">{balls.length} balls</span>
      </div>
      {recentBalls.length === 0 ? (
        <p className="empty-state">The first delivery will appear here.</p>
      ) : (
        <ol className="ball-list" aria-live="polite" aria-relevant="additions">
          {recentBalls.map((ball) => (
            <li className="ball-row" key={ball.sequence}>
              <span
                className={`ball-result ${ball.wickets ? "is-wicket" : ball.total_runs >= 4 ? "is-boundary" : ""}`}
              >
                {ballLabel(ball)}
              </span>
              <span className="ball-over">
                {ball.over_number - 1}.{ball.ball_number}
              </span>
              <span className="ball-description">
                <strong>{ball.batter}</strong>
                <span>vs {ball.bowler}</span>
              </span>
              <span className="ball-total">
                {ball.total_runs} {ball.total_runs === 1 ? "run" : "runs"}
              </span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
