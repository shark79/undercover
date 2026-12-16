import pytest

from agent import __main__ as cli


@pytest.fixture
def seen(monkeypatch):
    calls = []
    monkeypatch.setattr(
        cli, "load_dotenv", lambda **kwargs: calls.append(("dotenv", kwargs))
    )
    monkeypatch.setattr(
        cli, "run_queue", lambda cap: calls.append(("queue", cap)) or "Summary"
    )
    monkeypatch.setattr(
        cli,
        "screen_application",
        lambda i, run: calls.append(("screen", i, run)) or f"{i}: report",
    )
    return calls


def test_no_arguments_works_the_whole_queue(seen, capsys):
    cli.main([])
    assert seen == [("dotenv", {"override": True}), ("queue", None)]
    assert capsys.readouterr().out == "Summary\n"


def test_cap_sets_the_cap(seen):
    cli.main(["--cap", "5"])
    assert seen[1:] == [("queue", 5)]


def test_application_ids_run_the_screener_alone_with_no_run(seen, capsys):
    cli.main(["APP-5001", "APP-5002"])
    assert seen[1:] == [("screen", "APP-5001", None), ("screen", "APP-5002", None)]
    assert capsys.readouterr().out == "APP-5001: report\nAPP-5002: report\n"


def test_a_cap_under_one_is_refused_without_a_traceback(seen, capsys):
    with pytest.raises(SystemExit):
        cli.main(["--cap", "0"])
    assert "--cap must be at least 1" in capsys.readouterr().err
    assert seen[1:] == []
