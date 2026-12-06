import { getInstructions } from "../api";
import { useLoad } from "../useLoad";
import { ErrorMessage } from "./ErrorMessage";

export function InstructionsPage() {
  const { data, error } = useLoad(getInstructions, "instructions");
  if (error) return <ErrorMessage message={error} />;
  if (!data) return <p>Loading the instructions</p>;
  return (
    <>
      <h1>Agent instructions</h1>
      <p className="muted">These are read only.</p>
      <h2>Running the queue</h2>
      <section className="panel">
        <pre className="text">{data.queue}</pre>
      </section>
      <h2>Screening an application</h2>
      <section className="panel">
        <pre className="text">{data.screen}</pre>
      </section>
    </>
  );
}
