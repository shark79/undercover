"""Screen every waiting application in queue order, or the ids given."""

import sys
from uuid import uuid4

from agent.main import backend, run


def waiting() -> list[str]:
    """Return the waiting applications' ids, in queue order."""
    with backend() as client:
        queue = client.get("/api/applications").json()
    return [a["application_id"] for a in queue if a["status"] == "waiting"]


def outcome(application_id: str) -> str:
    """Describe where an application stands after a run."""
    with backend() as client:
        body = client.get(f"/api/applications/{application_id}").json()
    screen = body["screen"]
    if screen is None:
        return f"{application_id}: {body['status']}, no screen"
    return (
        f"{application_id}: {screen['decision']}, {screen['score']:.1f},"
        f" {body['status']}\n  {screen['rationale']}"
    )


def main(ids: list[str]) -> None:
    """Screen each application in turn, reporting failures and going on."""
    for application_id in ids or waiting():
        try:
            run(application_id, uuid4().hex)
        except Exception as error:  # noqa: BLE001
            print(f"{application_id}: failed, {error}")
            continue
        print(outcome(application_id))


if __name__ == "__main__":
    main(sys.argv[1:])
