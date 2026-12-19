"""CLI entry-point regressions."""

from typer.testing import CliRunner

from ai_tax_prep.cli.app import app


def test_ui_command_starts_loopback_server_without_browser(monkeypatch):
    calls: list[bool | None] = []
    monkeypatch.setattr(
        "ai_tax_prep.web.__main__.run_server",
        lambda *, open_browser=None: calls.append(open_browser),
    )

    result = CliRunner().invoke(app, ["ui", "--no-open"])

    assert result.exit_code == 0
    assert "available locally" in result.stdout
    assert calls == [False]
