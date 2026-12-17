"""Screen the applications named, each alone: uv run -m agent APP-5001 [IDS]."""

import argparse

from dotenv import load_dotenv

from agent.screener import screen_alone


def main(argv: list[str] | None = None) -> None:
    """Screen the ids named, each alone (or carried on); with none, print the usage."""
    load_dotenv(override=True)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ids", nargs="*", help="applications to screen, with no run")
    args = parser.parse_args(argv)
    if not args.ids:
        parser.error("name the applications to screen, such as APP-5001")
    for application_id in args.ids:
        print(screen_alone(application_id))


if __name__ == "__main__":
    main()
