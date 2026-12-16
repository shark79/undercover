def role(
    start: str | None = "2020-01",
    end: str | None = "present",
    ai=True,
    engineering=True,
):
    return {
        "title": "Engineer, Acme",
        "start": start,
        "end": end,
        "kind": "full_time",
        "engineering": engineering,
        "ai_shipped": ai,
    }


def count(client, application_id, roles):
    return client.post(
        f"/api/applications/{application_id}/months", json={"roles": roles}
    )


def start(client, application_id, roles=None):
    """Start an application and count its months; by default K1 and K2 pass."""
    response = client.post(
        f"/api/applications/{application_id}/start", json={"thread_id": "t1"}
    )
    assert response.status_code == 200
    assert count(client, application_id, roles or [role()]).status_code == 200
    return response


def submit(client, application_id, screen):
    return client.post(f"/api/applications/{application_id}/screen", json=screen)


def release(client, application_id):
    return client.post(f"/api/applications/{application_id}/release")


def test_approve_is_decided_and_released_once(client, make_screen):
    start(client, "APP-5001")
    body = submit(client, "APP-5001", make_screen("approve")).json()
    assert body["status"] == "in_progress"
    assert body["screen"]["score"] == 60.0
    assert body["screen"]["requires_sign_off"] is False
    first = release(client, "APP-5001").json()
    assert (first["status"], bool(first["released_at"])) == ("decided", True)
    assert release(client, "APP-5001").json() == first


def test_backend_computes_the_score(client, make_screen):
    start(client, "APP-5001")
    body = submit(client, "APP-5001", make_screen("approve", rating=5)).json()
    assert body["screen"]["score"] == 100.0


def test_reject_needs_sign_off_before_release(client, make_screen):
    start(client, "APP-5001")
    body = submit(client, "APP-5001", make_screen("reject")).json()
    assert body["status"] == "waiting_for_sign_off"
    assert body["screen"]["requires_sign_off"] is True
    assert release(client, "APP-5001").status_code == 409
    signed = client.post(
        "/api/applications/APP-5001/sign-off", json={"recruiter_id": "REC-01"}
    ).json()
    assert signed["status"] == "in_progress"
    assert signed["sign_off"]["recruiter_id"] == "REC-01"
    assert release(client, "APP-5001").json()["status"] == "decided"
    assert release(client, "APP-5001").status_code == 200


def test_k4_reject_needs_no_sign_off(client, make_screen):
    for application_id in ("APP-5009", "APP-5010"):
        start(client, application_id)
        body = submit(client, application_id, make_screen("reject", k4="fail")).json()
        assert body["status"] == "in_progress"
        assert body["screen"]["requires_sign_off"] is False
        assert release(client, application_id).json()["status"] == "decided"
        assert release(client, application_id).status_code == 200


def test_k4_must_match_the_answers(client, make_screen):
    start(client, "APP-5001")
    refused = submit(client, "APP-5001", make_screen("reject", k4="fail"))
    assert refused.status_code == 422
    assert "pass" in refused.json()["detail"]
    start(client, "APP-5009")
    assert submit(client, "APP-5009", make_screen("approve")).status_code == 422


def test_blank_work_authorization_must_be_a_hold(client, make_screen):
    start(client, "APP-5020")
    for decision in ("reject", "approve"):
        screen = make_screen(decision, k4="unclear")
        assert submit(client, "APP-5020", screen).status_code == 422
    body = submit(client, "APP-5020", make_screen("hold", k4="unclear")).json()
    assert body["status"] == "decided"
    assert release(client, "APP-5020").status_code == 409


def test_refusals(client, make_screen):
    assert submit(client, "APP-5001", make_screen()).status_code == 409
    start(client, "APP-5001")
    again = client.post("/api/applications/APP-5001/start", json={"thread_id": "t2"})
    assert again.status_code == 409
    screen = make_screen()
    screen["ratings"]["C1"]["rating"] = 6
    assert submit(client, "APP-5001", screen).status_code == 422
    screen = make_screen()
    del screen["ratings"]["C8"]
    assert submit(client, "APP-5001", screen).status_code == 422
    assert submit(client, "APP-5001", make_screen()).status_code == 200
    assert submit(client, "APP-5001", make_screen()).status_code == 200
    assert submit(client, "APP-5001", make_screen(rating=4)).status_code == 409
    assert release(client, "APP-5002").status_code == 409


def test_sign_off_rules(client, make_screen):
    def sign_off(recruiter_id):
        return client.post(
            "/api/applications/APP-5001/sign-off", json={"recruiter_id": recruiter_id}
        )

    assert sign_off("REC-01").status_code == 409
    start(client, "APP-5001")
    submit(client, "APP-5001", make_screen("reject"))
    assert sign_off("REC-03").status_code == 403
    assert sign_off("REC-99").status_code == 404
    assert sign_off("REC-02").status_code == 200
    assert sign_off("REC-01").status_code == 409


def fail(client, application_id, error="The model timed out"):
    return client.post(
        f"/api/applications/{application_id}/fail", json={"error": error}
    )


def test_fail_twice_leaves_it_for_a_recruiter(client):
    start(client, "APP-5001")
    body = fail(client, "APP-5001").json()
    assert (body["status"], body["attempts"]) == ("waiting", 1)
    steps = client.get("/api/applications/APP-5001/steps").json()
    assert [s["kind"] for s in steps] == ["start", "error"]
    assert steps[-1]["detail"] == "The model timed out"
    start(client, "APP-5001")
    body = fail(client, "APP-5001").json()
    assert (body["status"], body["attempts"]) == ("left_for_recruiter", 2)
    assert (
        client.post(
            "/api/applications/APP-5001/start", json={"thread_id": "t3"}
        ).status_code
        == 409
    )


def test_fail_needs_an_in_progress_application(client):
    assert fail(client, "APP-5001").status_code == 409
    assert fail(client, "APP-5001", "").status_code == 422
    assert client.post("/api/applications/APP-5001/abandon", json={}).status_code == 404


def test_steps(client):
    step = client.post(
        "/api/applications/APP-5001/steps",
        json={"kind": "tool_call", "detail": "get_rubric"},
    ).json()
    assert step["kind"] == "tool_call"
    assert client.get("/api/applications/APP-5001/steps").json() == [step]
    assert client.get("/api/applications/APP-0000/steps").status_code == 404


def test_calculate_score(client):
    ratings = {f"C{i}": {"rating": 3, "evidence": "Built an API"} for i in range(1, 9)}
    assert client.post("/api/score", json=ratings).json() == {"score": 60.0}
    ratings["C1"]["rating"] = 9
    assert client.post("/api/score", json=ratings).status_code == 422


def test_screening_input_leaves_out_source_and_contacts(client):
    body = client.get("/api/applications/APP-5001/screening-input").json()
    assert body["resume_text"]
    assert body["sponsorship_available"] is False
    assert [q["question_id"] for q in body["screening_questions"]] == [
        "SQ1",
        "SQ2",
        "SQ3",
        "SQ4",
    ]
    assert not {"source", "candidate_id", "email", "phone", "name"} & set(body)


def test_queue_shows_decision_and_score(client, make_screen):
    start(client, "APP-5001")
    submit(client, "APP-5001", make_screen("approve"))
    first = client.get("/api/applications").json()[0]
    assert (first["decision"], first["score"]) == ("approve", 60.0)


def test_approve_must_meet_the_rubric(client, make_screen):
    start(client, "APP-5001")
    low_c3 = make_screen("approve", rating=4)
    low_c3["ratings"]["C3"]["rating"] = 2
    held = make_screen("approve")
    held["hold_reasons"] = ["Dates are missing"]
    low_score = make_screen("approve", rating=3)
    low_score["ratings"]["C8"]["rating"] = 2
    for screen in (low_c3, held, low_score):
        assert submit(client, "APP-5001", screen).status_code == 422
    assert submit(client, "APP-5001", make_screen("approve")).status_code == 200


def test_a_screen_needs_a_months_count(client, make_screen):
    client.post("/api/applications/APP-5001/start", json={"thread_id": "t1"})
    refused = submit(client, "APP-5001", make_screen("approve"))
    assert refused.status_code == 422
    assert "no months count" in refused.json()["detail"]


def test_k1_and_k2_follow_the_months_count(client, make_screen):
    start(client, "APP-5001", roles=[role(ai=False)])
    refused = submit(client, "APP-5001", make_screen("approve"))
    assert refused.json()["detail"] == "K2 is fail from the months count, not pass"
    failed = make_screen("approve")
    failed["knockouts"]["K2"] = "fail"
    assert "An approve needs" in submit(client, "APP-5001", failed).json()["detail"]
    failed["decision"] = "reject"
    assert submit(client, "APP-5001", failed).status_code == 200


def test_a_missing_date_makes_the_knock_out_unclear_and_a_hold(client, make_screen):
    start(client, "APP-5002", roles=[role("2025-06", "2025-12"), role(None, None)])
    unclear = make_screen("approve")
    unclear["knockouts"].update(K1="unclear", K2="unclear")
    assert submit(client, "APP-5002", unclear).json()["detail"] == (
        "An unclear knock-out is a hold"
    )
    unclear["decision"] = "reject"
    assert submit(client, "APP-5002", unclear).status_code == 422
    unclear["decision"] = "hold"
    unclear["hold_reasons"] = ["A role has no dates"]
    assert submit(client, "APP-5002", unclear).status_code == 200


def test_a_count_is_stored_and_a_recount_replaces_it(client):
    assert count(client, "APP-5001", [role()]).status_code == 409
    start(client, "APP-5001", roles=[role(ai=False)])
    stored = client.get("/api/applications/APP-5001").json()["months"]
    assert (stored["K1"]["result"], stored["K2"]["result"]) == ("pass", "fail")
    assert stored["roles"][0]["ai_shipped"] is False
    recount = count(client, "APP-5001", [role()]).json()
    assert recount["K2"]["result"] == "pass"
    stored = client.get("/api/applications/APP-5001").json()["months"]
    assert stored == recount
    assert count(client, "APP-5001", [role("Feb 2024")]).status_code == 422
    assert client.get("/api/applications/APP-5002").json()["months"] is None


def test_a_failed_attempt_leaves_no_count(client):
    start(client, "APP-5001")
    fail(client, "APP-5001")
    assert client.get("/api/applications/APP-5001").json()["months"] is None
