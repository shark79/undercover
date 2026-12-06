from backend import documents


def test_the_documents_split_into_numbered_sections():
    ids = [s.section_id for s in documents.all_sections()]
    assert ids == [f"rubric-{i}" for i in range(1, 9)] + [
        f"job-description-{i}" for i in range(1, 5)
    ]
    titles = {s.section_id: s.title for s in documents.all_sections()}
    assert titles["rubric-3"] == "Knock-outs"
    assert titles["job-description-3"] == "Required"


def test_read_section(client):
    body = client.get("/api/sections/rubric-3").json()
    assert body["document"] == "rubric"
    assert body["title"] == "Knock-outs"
    assert body["text"].startswith("## 3. Knock-outs")
    assert "| K1" in body["text"]
    assert "month" in body["text"]
    assert "## 4." not in body["text"]
    job = client.get("/api/sections/job-description-1").json()
    assert job["document"] == "job description"
    assert client.get("/api/sections/rubric-9").status_code == 404


def test_the_documents_are_only_read_as_sections(client):
    assert client.get("/api/rubric").status_code == 404
    assert client.get("/api/job-description").status_code == 404


def test_instructions(client):
    body = client.get("/api/instructions").json()
    assert set(body) == {"queue", "screen"}
    assert body["screen"].startswith("# The ResumeScreener Agent")
    assert body["queue"].startswith("# ")
