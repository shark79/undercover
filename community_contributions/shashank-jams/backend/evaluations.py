"""Evaluations: copies of a labelled set, scored against the recruiters' decisions.

With `scoring.py`, this is the only reader of the answer key (`answers`): no
application operation reads it, so an agent screening a copy never meets it.
"""

import json
from collections import Counter

from sqlalchemy import Connection, RowMapping

from backend import db, scoring
from backend.schemas import EvaluationRow, ItemScore, ItemScores, Measures, Run

# How agent/graph.py labels a submit_screen step the server forced or the tool checked.
SUBMIT = "submit_screen (%"
FORCED = "submit_screen (forced)"


def copy_set(
    conn: Connection, run_id: str, number: int, set_name: str, tiny: bool
) -> None:
    """Make a waiting copy of each application in the set, or of its tiny ones.

    A copy's id is `E<run number>-<original id>`, written into its record too, and
    its `run_id` is the evaluation that owns it. `tiny` is read from the applications,
    never from the key.
    """
    originals = db.all_rows(
        conn,
        "SELECT application_id, record FROM labelled_applications"
        " WHERE set_name = :set AND tiny >= :least ORDER BY application_id",
        set=set_name,
        least=int(tiny),
    )
    for original in originals:
        copy_id = f"E{number}-{original['application_id']}"
        record = {**json.loads(original["record"]), "application_id": copy_id}
        db.write(
            conn,
            "INSERT INTO applications (application_id, submitted_on, status, record,"
            " run_id, copy_of) VALUES (:id, :submitted_on, 'waiting', :record,"
            " :run_id, :copy_of)",
            id=copy_id,
            submitted_on=record["submitted_on"],
            record=json.dumps(record),
            run_id=run_id,
            copy_of=original["application_id"],
        )


def copies_of(conn: Connection, run_id: str, set_name: str) -> list[RowMapping]:
    """Return an evaluation's copies with their screens and the recruiters' answers."""
    return db.all_rows(
        conn,
        "SELECT a.application_id, a.copy_of, a.status, a.attempts, a.parked,"
        " s.record AS screen, k.record AS answer FROM applications a"
        " LEFT JOIN screens s ON s.application_id = a.application_id"
        " LEFT JOIN answers k ON k.set_name = :set AND k.application_id = a.copy_of"
        " WHERE a.run_id = :run_id AND a.copy_of IS NOT NULL ORDER BY a.copy_of",
        run_id=run_id,
        set=set_name,
    )


def score_row(copy: RowMapping, cost: float, seconds: float | None) -> EvaluationRow:
    """Score one copy: the recruiter's decision beside the agent's, and the misses.

    An application the agent didn't decide counts as a hold, and never as accurate.
    """
    expected = json.loads(copy["answer"])
    screen = json.loads(copy["screen"]) if copy["screen"] else None
    result = scoring.check(expected, screen)
    misses = (
        ["no screen"]
        if screen is None
        else [c for c in scoring.CHECKS if result[c] is False]
    )
    decided = screen["decision"] if screen else None
    return EvaluationRow(
        application_id=copy["application_id"],
        original_id=copy["copy_of"],
        status=copy["status"],
        recruiter_decision=expected["decision"],
        agent_decision=decided,
        score=screen["score"] if screen else None,
        misses=misses,
        mistake_cost=scoring.mistake_cost(expected["decision"], decided or "hold"),
        cost=cost,
        seconds=seconds,
    )


def screen_routes(conn: Connection, run_id: str, screened: list[str]) -> Counter[str]:
    """Count the run's accepted screens by how they were made: forced or checked.

    The accepted screen is the last `submit_screen` call on its copy: the model's
    part ends there. Calls that were refused, and copies that never screened, don't
    count.
    """
    steps = db.all_rows(
        conn,
        "SELECT st.application_id, st.detail FROM steps st JOIN applications a"
        " ON a.application_id = st.application_id WHERE a.run_id = :run_id"
        " AND a.copy_of IS NOT NULL AND st.kind = 'tool_call'"
        " AND st.detail LIKE :submit ORDER BY st.step_id",
        run_id=run_id,
        submit=SUBMIT,
    )
    last = {s["application_id"]: s["detail"] for s in steps}
    return Counter(
        "forced" if last[i].startswith(FORCED) else "checked"
        for i in screened
        if i in last
    )


def score_evaluation(
    conn: Connection, run: Run
) -> tuple[Measures, list[EvaluationRow]]:
    """Return an evaluation's measures and a row for each copy, from the records.

    The run's own cost and `seconds` are the figures the run panel shows.
    """
    copies = copies_of(conn, run.run_id, str(run.set))
    spent = db.seconds_by_application(db.work_spans(conn, run.run_id))
    costs = {a.application_id: a.cost for a in run.applications}
    rows = [
        score_row(c, costs[c["application_id"]], spent.get(c["application_id"]))
        for c in copies
    ]
    screened = [r.application_id for r in rows if r.agent_decision]
    routes = screen_routes(conn, run.run_id, screened)
    return measures(copies, rows, run, spent, routes), rows


def measures(
    copies: list[RowMapping],
    rows: list[EvaluationRow],
    run: Run,
    spent: dict[str, float],
    routes: Counter[str],
) -> Measures:
    """Work out the scoreboard's figures for one evaluation."""
    total = len(rows) or 1
    decided = [r.agent_decision or "hold" for r in rows]
    right = sum(d == r.recruiter_decision for d, r in zip(decided, rows, strict=True))
    return Measures(
        decision_accuracy=right / total,
        accuracy=sum(not r.misses for r in rows) / total,
        mistake_cost=sum(r.mistake_cost for r in rows),
        straight_through=sum(d != "hold" for d in decided) / total,
        cost=run.cost,
        cost_per_application=run.cost / total,
        seconds=run.seconds,
        slowest=max(spent.values()) if spent else None,
        seconds_per_application=sum(spent.values()) / len(spent) if spent else None,
        failed_attempts=sum(c["attempts"] for c in copies),
        parked=sum(c["parked"] for c in copies),
        forced=routes["forced"],
        checked=routes["checked"],
    )


def item_scores(
    measured: Measures, rows: list[EvaluationRow], client_retries: int | None
) -> ItemScores:
    """The numbers the service's Langfuse experiment records: no field of the key."""
    figures = {k: v for k, v in measured.model_dump().items() if v is not None}
    if client_retries is not None:
        figures["client_retries"] = client_retries
    return ItemScores(
        measures=figures,
        items=[
            ItemScore(
                application_id=r.original_id,
                copy_id=r.application_id,
                decision_correct=int(
                    (r.agent_decision or "hold") == r.recruiter_decision
                ),
                correct=int(not r.misses),
                mistake_cost=r.mistake_cost,
                llm_cost=r.cost,
                seconds=r.seconds or 0,
            )
            for r in rows
        ],
    )
