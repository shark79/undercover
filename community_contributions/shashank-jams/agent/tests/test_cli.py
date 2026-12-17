import pytest

from agent import __main__ as cli


@pytest.fixture
def seen(monkeypatch):
    calls = []
    monkeypatch.setattr(
        cli, "load_dotenv", lambda **kwargs: calls.append(("dotenv", kwargs))
    )
    monkeypatch.setattr(
        cli,
        "screen_alone",
        lambda i: calls.append(("screen", i)) or f"{i}: report",
    )
    return calls


def test_application_ids_run_the_screener_alone_with_no_run(seen, capsys):
    cli.main(["APP-5001", "APP-5002"])
    assert seen[1:] == [("screen", "APP-5001"), ("screen", "APP-5002")]
    assert capsys.readouterr().out == "APP-5001: report\nAPP-5002: report\n"


def test_no_ids_print_the_usage_and_work_nothing(seen, capsys):
    with pytest.raises(SystemExit) as stop:
        cli.main([])
    assert stop.value.code == 2
    err = capsys.readouterr().err
    assert "name the applications to screen" in err
    assert "usage:" in err
    assert seen[1:] == []


def test_the_queue_flags_are_gone(seen, capsys):
    with pytest.raises(SystemExit):
        cli.main(["--cap", "5"])
    assert seen[1:] == []
