import type { Ball } from "@/lib/types";

export function Commentary({ balls }: { balls: Ball[] }) {
  const entries = balls
    .filter((ball) => ball.commentary)
    .slice(-5)
    .reverse();

  return (
    <section className="panel section-card" aria-labelledby="commentary-heading">
      <div className="section-heading">
        <div>
          <p className="eyebrow">AI · delivery facts only</p>
          <h2 id="commentary-heading">Commentary</h2>
        </div>
        <span className="ai-mark" aria-hidden="true">
          AI
        </span>
      </div>
      {entries.length === 0 ? (
        <p className="empty-state">
          Commentary will appear shortly after each delivery.
        </p>
      ) : (
        <ul className="commentary-list" aria-live="polite">
          {entries.map((ball) => (
            <li key={ball.sequence}>
              <span className="commentary-over">
                {ball.over_number - 1}.{ball.ball_number}
              </span>
              <p>{ball.commentary}</p>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
