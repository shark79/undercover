import { useEffect, useState } from "react";
import { checkHealth } from "./api";
import { ApplicationPage } from "./components/ApplicationPage";
import { InstructionsPage } from "./components/InstructionsPage";
import { EvaluationPage } from "./components/EvaluationPage";
import { QueuePage } from "./components/QueuePage";
import { ScoreboardPage } from "./components/ScoreboardPage";
import { useHash } from "./useHash";

function Page({ route }: Readonly<{ route: string }>) {
  const id = /^\/applications\/([\w-]+)$/.exec(route)?.[1];
  if (id) return <ApplicationPage key={id} id={id} />;
  const run = /^\/scoreboard\/([\w-]+)$/.exec(route)?.[1];
  if (run) return <EvaluationPage key={run} id={run} />;
  if (route === "/scoreboard") return <ScoreboardPage />;
  if (route === "/instructions") return <InstructionsPage />;
  return <QueuePage />;
}

export function App() {
  const [status, setStatus] = useState("checking");
  const route = useHash();

  useEffect(() => {
    void checkHealth()
      .then(() => "up")
      .catch(() => "down")
      .then(setStatus);
  }, []);

  return (
    <>
      <header className="top">
        <a href="#/" className="brand">
          ResumeScreener
        </a>
        <nav aria-label="Main">
          <a href="#/">Queue</a>
          <a href="#/scoreboard">Scoreboard</a>
          <a href="#/instructions">Instructions</a>
        </nav>
        <span className="mono muted health">Backend: {status}</span>
      </header>
      <main>
        <Page route={route} />
      </main>
    </>
  );
}
