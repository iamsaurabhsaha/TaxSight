"""CLI entry-point regressions."""

from typer.testing import CliRunner

from ai_tax_prep.cli.app import app


def test_ui_command_starts_loopback_server_without_browser(monkeypatch):
    calls: list[bool | None] = []
    monkeypatch.setattr(
        "ai_tax_prep.web.__main__.run_server",
        lambda *, open_browser=None: calls.append(open_browser),
    )
    monkeypatch.setattr("ai_tax_prep.web.__main__.port_in_use", lambda host, port: False)

    result = CliRunner().invoke(app, ["ui", "--no-open"])

    assert result.exit_code == 0
    assert "available locally" in result.stdout
    assert calls == [False]


def test_ui_command_does_not_announce_url_when_port_is_busy(monkeypatch):
    monkeypatch.setattr("ai_tax_prep.web.__main__.port_in_use", lambda host, port: True)
    monkeypatch.setattr("ai_tax_prep.web.__main__.run_server", lambda *, open_browser=None: None)

    result = CliRunner().invoke(app, ["ui", "--no-open"])

    assert "available locally" not in result.stdout


def test_ui_refuses_to_start_when_port_is_taken(monkeypatch, capsys):
    import socket

    import pytest

    from ai_tax_prep.web import __main__ as web_main

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        monkeypatch.setenv("TAX_PREP_UI_PORT", str(port))
        monkeypatch.setattr(web_main.uvicorn, "run", lambda *args, **kwargs: pytest.fail("server should not start"))

        assert web_main.port_in_use("127.0.0.1", port) is True
        with pytest.raises(SystemExit) as stopped:
            web_main.run_server(open_browser=False)

    assert stopped.value.code == 1
    assert f"Port {port} is already in use" in capsys.readouterr().err


def test_free_port_is_not_reported_busy():
    import socket

    from ai_tax_prep.web.__main__ import port_in_use

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    assert port_in_use("127.0.0.1", port) is False
