import { criterionNames, formatScore, knockoutNames } from "../format";
import type { Screen } from "../types";
import { DecisionBadge } from "./StatusBadge";

export function ScreenPanel({ screen }: Readonly<{ screen: Screen }>) {
  return (
    <section className="panel" aria-labelledby="screen-heading">
      <div className="screen-head">
        <h2 id="screen-heading">Screen</h2>
        <DecisionBadge decision={screen.decision} />
        <span className="score mono">{formatScore(screen.score)}</span>
      </div>
      <p className="rationale">{screen.rationale}</p>
      {screen.hold_reasons.length > 0 && (
        <ul className="hold-reasons">
          {screen.hold_reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
      )}
      <h3>Knock-outs</h3>
      <ul className="plain">
        {Object.entries(screen.knockouts).map(([id, outcome]) => (
          <li key={id} data-testid="knockout" className="row">
            <span className="mono">{id}</span>
            <span>{knockoutNames[id]}</span>
            <span className={`outcome ${outcome}`}>{outcome}</span>
          </li>
        ))}
      </ul>
      <h3>Ratings</h3>
      <ul className="plain">
        {Object.entries(screen.ratings).map(([id, r]) => (
          <li key={id} data-testid="rating" className="rating">
            <div className="row">
              <span className="mono">{id}</span>
              <span>{criterionNames[id]}</span>
              <span className="mono">{r.rating} of 5</span>
            </div>
            <p className="evidence">{r.evidence}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}
