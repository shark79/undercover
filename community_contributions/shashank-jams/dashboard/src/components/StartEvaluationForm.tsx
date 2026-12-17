import { useState } from "react";
import { startEvaluation } from "../api";
import { setLabels } from "../format";
import type { LabelledSet } from "../types";
import { useStart } from "../useStart";
import { ErrorMessage } from "./ErrorMessage";

export function StartEvaluationForm({
  onStarted,
}: Readonly<{ onStarted: () => void }>) {
  const [set, setSet] = useState<LabelledSet>("evaluation");
  const [tiny, setTiny] = useState(false);
  const [atOnce, setAtOnce] = useState("3");
  const { error, sending, submit } = useStart(
    () => startEvaluation(set, tiny, Number(atOnce)),
    onStarted,
  );

  return (
    <form className="start-dispatch" onSubmit={submit} noValidate>
      <label>
        <span>Set</span>
        <select
          value={set}
          onChange={(e) => {
            setSet(e.target.value as LabelledSet);
          }}
        >
          {(Object.keys(setLabels) as LabelledSet[]).map((key) => (
            <option key={key} value={key}>
              {setLabels[key]}
            </option>
          ))}
        </select>
      </label>
      <label>
        <span>Size</span>
        <select
          value={tiny ? "tiny" : "whole"}
          onChange={(e) => {
            setTiny(e.target.value === "tiny");
          }}
        >
          <option value="whole">Whole</option>
          <option value="tiny">Tiny</option>
        </select>
      </label>
      <label>
        <span>At once</span>
        <input
          className="mono"
          type="number"
          value={atOnce}
          onChange={(e) => {
            setAtOnce(e.target.value);
          }}
        />
      </label>
      <button className="primary" type="submit" disabled={sending}>
        Start evaluation
      </button>
      {error && <ErrorMessage message={error} />}
    </form>
  );
}
