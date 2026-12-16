import { useCallback, useEffect, useState } from "react";
import { getApplication, getHistory, getSteps } from "../api";
import { formatTime, safeUrl } from "../format";
import type { Application, Step } from "../types";
import { useLoad } from "../useLoad";
import { AttemptPanel } from "./AttemptPanel";
import { ErrorMessage } from "./ErrorMessage";
import { MonthsPanel } from "./MonthsPanel";
import { ReleasePanel } from "./ReleasePanel";
import { ScreenPanel } from "./ScreenPanel";
import { SignOffPanel } from "./SignOffPanel";
import { StepsPanel } from "./StepsPanel";
import { StatusBadge } from "./StatusBadge";

const POLL_MS = 2000;

function SafeLink({ type, url }: Readonly<{ type: string; url: string }>) {
  const href = safeUrl(url);
  if (!href)
    return (
      <span className="mono">
        {type}: {url}
      </span>
    );
  return (
    <a href={href} target="_blank" rel="noopener noreferrer">
      {type}
    </a>
  );
}

export function ApplicationPage({ id }: Readonly<{ id: string }>) {
  const history = useLoad(() => getHistory(id), id);
  const [app, setApp] = useState<Application>();
  const [steps, setSteps] = useState<Step[]>([]);
  const [error, setError] = useState<string>();

  const refresh = useCallback(
    () =>
      Promise.all([getApplication(id), getSteps(id)])
        .then(([a, s]) => {
          setApp(a);
          setSteps(s);
        })
        .catch((e: unknown) => {
          setError(e instanceof Error ? e.message : String(e));
        }),
    [id],
  );

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const status = app?.status;
  useEffect(() => {
    // Waiting too, so a page opened before the agent starts sees the run.
    if (status !== "waiting" && status !== "in_progress") return;
    const timer = setInterval(() => {
      void refresh();
    }, POLL_MS);
    return () => {
      clearInterval(timer);
    };
  }, [status, refresh]);

  if (error) return <ErrorMessage message={error} />;
  if (!app) return <p>Loading the application</p>;

  return (
    <>
      <p>
        <a href="#/">Back to the queue</a>
      </p>
      <div className="title-row">
        <h1 className="mono">{app.application_id}</h1>
        <StatusBadge status={app.status} />
        <span className="muted">Submitted {app.submitted_on}</span>
      </div>
      <div className="columns">
        <div className="stack">
          <section className="panel">
            <h2>Screening answers</h2>
            <ul className="plain">
              {app.screening_answers.map((a) => (
                <li key={a.question_id} className="row">
                  <span className="mono">{a.question_id}</span>
                  <span>{a.answer || "Blank"}</span>
                </li>
              ))}
            </ul>
          </section>
          <section className="panel">
            <h2>Resume</h2>
            <pre className="text">{app.resume_text}</pre>
          </section>
          <section className="panel">
            <h2>Cover letter</h2>
            <p className="text">{app.cover_letter || "None"}</p>
          </section>
          <section className="panel">
            <h2>Links</h2>
            {app.links.length === 0 ? (
              <p>None</p>
            ) : (
              <ul className="plain">
                {app.links.map((l) => (
                  <li key={l.url}>
                    <SafeLink type={l.type} url={l.url} />
                  </li>
                ))}
              </ul>
            )}
          </section>
          <section className="panel">
            <h2>Earlier applications</h2>
            {history.data?.length ? (
              <ul className="plain">
                {history.data.map((h) => (
                  <li key={h.application_id}>
                    <span className="mono">{h.application_id}</span> {h.title},
                    applied {h.applied_on}, {h.outcome} at {h.stage_reached}
                  </li>
                ))}
              </ul>
            ) : (
              <p>None</p>
            )}
          </section>
        </div>
        <div className="stack">
          {app.screen ? (
            <ScreenPanel screen={app.screen} />
          ) : (
            <AttemptPanel application={app} steps={steps} />
          )}
          {app.months && <MonthsPanel months={app.months} />}
          {app.status === "waiting_for_sign_off" && (
            <SignOffPanel application={app} onChange={setApp} />
          )}
          <ReleasePanel application={app} onChange={setApp} />
          {app.sign_off && (
            <p className="muted">
              Signed off by {app.sign_off.recruiter_id},{" "}
              {formatTime(app.sign_off.at)}
            </p>
          )}
          <StepsPanel steps={steps} />
        </div>
      </div>
    </>
  );
}
