"""The backend's rules for work that waits and survives a restart."""

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import agent_service, db, settings
from backend.main import app
from backend.tests.test_screening import count, release, role, start, submit

REAL_SEND = agent_service.send
APP = "APP-5001"
DEV_SERVICE = "http://127.0.0.1:8102"  # where npm run dev runs the agent service


def application(client, application_id=APP):
    return client.get(f"/api/applications/{application_id}").json()


def kinds(client, application_id=APP):
    steps = client.get(f"/api/applications/{application_id}/steps").json()
    return [s["kind"] for s in steps]


def sign_off(client, application_id=APP, recruiter_id="REC-01"):
    return client.post(
        f"/api/applications/{application_id}/sign-off",
        json={"recruiter_id": recruiter_id},
    )


def fail(client, application_id=APP):
    return client.post(
        f"/api/applications/{application_id}/fail", json={"error": "It broke"}
    )


def test_an_approve_stays_in_progress_until_released_once(client, make_screen):
    start(client, APP)
    assert submit(client, APP, make_screen("approve")).json()["status"] == "in_progress"
    first = release(client, APP)
    assert first.status_code == 200
    assert first.json()["status"] == "decided"
    assert first.json()["released_at"]
    again = release(client, APP)
    assert again.status_code == 200
    assert again.json() == first.json()
    assert kinds(client).count("release") == 1


def test_a_k4_rejection_is_released_with_no_sign_off(client, make_screen):
    start(client, "APP-5009")
    body = submit(client, "APP-5009", make_screen("reject", k4="fail")).json()
    assert body["status"] == "in_progress"
    assert release(client, "APP-5009").json()["status"] == "decided"


def test_a_hold_is_decided_at_once_and_never_released(client, make_screen):
    start(client, "APP-5020")
    body = submit(client, "APP-5020", make_screen("hold", k4="unclear")).json()
    assert body["status"] == "decided"
    assert release(client, "APP-5020").status_code == 409
    assert "release" not in kinds(client, "APP-5020")


def test_a_rejection_waits_for_a_sign_off_then_is_in_progress_until_released(
    client, make_screen, agent_calls
):
    start(client, APP)
    assert submit(client, APP, make_screen("reject")).json()["status"] == (
        "waiting_for_sign_off"
    )
    assert release(client, APP).status_code == 409
    signed = sign_off(client).json()
    assert signed["status"] == "in_progress"
    assert signed["sign_off"]["recruiter_id"] == "REC-01"
    assert signed["sign_off"]["name"] == "Avery Chen"
    assert signed["sign_off"]["at"]
    assert signed["released_at"] is None
    assert agent_calls == [APP]
    assert release(client, APP).json()["status"] == "decided"


def test_the_same_screen_twice_is_done_and_a_different_one_refused(client, make_screen):
    start(client, APP)
    first = submit(client, APP, make_screen("approve"))
    again = submit(client, APP, make_screen("approve"))
    assert again.status_code == 200
    assert again.json()["screen"] == first.json()["screen"]
    different = submit(client, APP, make_screen("approve", rating=4))
    assert different.status_code == 409
    assert application(client)["screen"] == first.json()["screen"]


def test_a_screened_applications_count_can_only_be_repeated(client, make_screen):
    start(client, APP)
    stored = application(client)["months"]
    submit(client, APP, make_screen("approve"))
    same = count(client, APP, [role()])
    assert same.status_code == 200
    assert same.json() == stored
    other = count(client, APP, [role(start="2025-01")])
    assert other.status_code == 409
    assert application(client)["months"] == stored


def run_start(client, run_id, application_id):
    return client.post(
        f"/api/runs/{run_id}/applications/{application_id}/start",
        json={"thread_id": f"t-{application_id}"},
    )


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_a_screened_application_left_unreleased_does_not_block_its_run(
    client, make_screen, decision
):
    run_id = client.post("/api/runs", json={"cap": 2}).json()["run_id"]
    assert run_start(client, run_id, APP).status_code == 200
    count(client, APP, [role()])
    submit(client, APP, make_screen(decision))
    if decision == "reject":
        sign_off(client)
    assert application(client)["status"] == "in_progress"
    assert run_start(client, run_id, "APP-5002").status_code == 200


def test_a_screened_application_cannot_be_failed(client, make_screen):
    start(client, APP)
    submit(client, APP, make_screen("approve"))
    assert fail(client).status_code == 409
    assert application(client)["attempts"] == 0
    start(client, "APP-5002")
    body = fail(client, "APP-5002").json()
    assert (body["status"], body["attempts"], body["months"]) == ("waiting", 1, None)


def test_a_restart_leaves_in_progress_work_and_unfinished_runs_alone(client, tmp_path):
    run_id = client.post("/api/runs", json={"cap": 1}).json()["run_id"]
    run_start(client, run_id, APP)
    db.init()
    with TestClient(app) as restarted:
        body = application(restarted)
        assert (body["status"], body["attempts"]) == ("in_progress", 0)
        assert restarted.get("/api/runs/latest").json()["finished_at"] is None


def test_finishing_a_run_fails_only_its_unscreened_application(client, make_screen):
    run_id = client.post("/api/runs", json={"cap": 2}).json()["run_id"]
    run_start(client, run_id, APP)
    count(client, APP, [role()])
    submit(client, APP, make_screen("approve"))
    run_start(client, run_id, "APP-5002")
    client.post(f"/api/runs/{run_id}/finish", json={"summary": "Stopped."})
    assert application(client)["status"] == "in_progress"
    second = application(client, "APP-5002")
    assert (second["status"], second["attempts"]) == ("waiting", 1)


def test_an_application_returns_its_run_and_thread(client):
    run_id = client.post("/api/runs", json={"cap": 1}).json()["run_id"]
    run_start(client, run_id, APP)
    body = application(client)
    assert (body["run_id"], body["thread_id"]) == (run_id, f"t-{APP}")
    summary = next(
        a for a in client.get("/api/applications").json() if a["application_id"] == APP
    )
    assert (summary["run_id"], summary["thread_id"]) == (run_id, f"t-{APP}")


def test_a_sign_off_stands_when_the_agent_cannot_be_reached(
    client, make_screen, monkeypatch
):
    monkeypatch.setattr(agent_service, "send", REAL_SEND)
    monkeypatch.setenv("RESUMESCREENER_AGENT", "http://127.0.0.1:9")
    start(client, APP)
    submit(client, APP, make_screen("reject"))
    response = sign_off(client)
    assert response.status_code == 200
    body = application(client)
    assert body["sign_off"]["recruiter_id"] == "REC-01"
    steps = client.get(f"/api/applications/{APP}/steps").json()
    assert steps[-1]["detail"] == agent_service.UNREACHABLE


def test_the_agent_is_called_once_the_sign_off_is_saved(
    client, make_screen, monkeypatch
):
    seen = []

    def send(application_id):
        seen.append(application(client)["sign_off"])

    monkeypatch.setattr(agent_service, "send", send)
    start(client, APP)
    submit(client, APP, make_screen("reject"))
    sign_off(client)
    assert seen
    assert seen[0]["recruiter_id"] == "REC-01"


def test_the_agent_is_sent_the_resume_for_the_application(monkeypatch):
    sent = []

    def post(url, timeout):
        sent.append((url, timeout))
        return httpx.Response(202, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setenv("RESUMESCREENER_AGENT", "http://agent.example")
    REAL_SEND(APP)
    assert sent == [(f"http://agent.example/api/applications/{APP}/resume", 5)]


@pytest.fixture(scope="module")
def dev_service_exported():
    """Point at the dev agent service before the autouse fixture runs."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("RESUMESCREENER_AGENT", DEV_SERVICE)
        yield


def test_no_test_reaches_a_running_agent_service(dev_service_exported):
    assert agent_service.send is not REAL_SEND
    assert settings.agent_url() != DEV_SERVICE


def test_a_rejection_that_needs_a_sign_off_is_never_released_without_one(
    client, make_screen
):
    start(client, APP)
    submit(client, APP, make_screen("reject"))
    with db.connection() as conn:
        db.write(
            conn,
            "UPDATE applications SET status = 'in_progress' WHERE application_id = :id",
            id=APP,
        )
    refused = release(client, APP)
    assert refused.status_code == 409
    assert "sign-off" in refused.json()["detail"]
    assert "release" not in kinds(client)
    assert application(client)["released_at"] is None


@pytest.mark.parametrize("kind", ["release", "start", "error"])
def test_only_the_backend_writes_a_start_an_error_or_a_release_step(client, kind):
    forged = client.post(
        f"/api/applications/{APP}/steps", json={"kind": kind, "detail": "Released"}
    )
    assert forged.status_code == 422
    assert kinds(client) == []
