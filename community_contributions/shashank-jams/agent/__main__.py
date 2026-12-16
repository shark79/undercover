"""Work the queue, or screen the applications named: uv run -m agent [--cap N] [IDS]."""

import argparse

from dotenv import load_dotenv

from agent.main import run_queue
from agent.screener import screen_application


def main(argv: list[str] | None = None) -> None:
    """Screen the ids named, each alone with no run, or work the queue in one run."""
    load_dotenv(override=True)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ids", nargs="*", help="applications to screen, with no run")
    parser.add_argument("--cap", type=int, help="most applications a run may screen")
    args = parser.parse_args(argv)
    if args.cap is not None and args.cap < 1:
        parser.error("--cap must be at least 1")
    if args.ids:
        for application_id in args.ids:
            print(screen_application(application_id, None))
    else:
        print(run_queue(args.cap))


if __name__ == "__main__":
    main()
