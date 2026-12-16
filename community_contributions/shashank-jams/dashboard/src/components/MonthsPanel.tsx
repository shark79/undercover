import { knockoutNames } from "../format";
import type { Count, Months } from "../types";

function counted(count: Count) {
  const needed = `${String(count.threshold)} needed`;
  if (count.months !== null) return `${String(count.months)} months, ${needed}`;
  if (count.longest === null)
    return `at least ${String(count.shortest)} months, a start date missing, ${needed}`;
  return `${String(count.shortest)} to ${String(count.longest)} months, ${needed}`;
}

export function MonthsPanel({ months }: Readonly<{ months: Months }>) {
  return (
    <section className="panel" aria-labelledby="months-heading">
      <h2 id="months-heading">Months counted</h2>
      <ul className="plain">
        {(["K1", "K2"] as const).map((id) => (
          <li key={id} data-testid="months" className="rating">
            <div className="row">
              <span className="mono">{id}</span>
              <span className="mono">{counted(months[id])}</span>
              <span className={`outcome ${months[id].result}`}>
                {months[id].result}
              </span>
            </div>
            <p className="muted">{knockoutNames[id]}</p>
            <ul className="plain">
              {months[id].calculation.map((line, i) => (
                // The list is rebuilt from the backend and never reordered.
                <li key={i} className="evidence">
                  {line}
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </section>
  );
}
