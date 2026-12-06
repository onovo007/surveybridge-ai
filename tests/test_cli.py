import json

from typer.testing import CliRunner

from surveybridge.cli import app
from surveybridge.models import Result
from surveybridge.services.application import ResearchService


def test_cli_health_and_invalid_project(monkeypatch, tmp_path):
    monkeypatch.setenv("SURVEYBRIDGE_WORKSPACE", str(tmp_path))
    runner = CliRunner()
    result = runner.invoke(app, ["healthcheck"])
    assert result.exit_code == 0 and '"remote_checked": false' in result.stdout
    result = runner.invoke(app, ["assess", "../escape"])
    assert result.exit_code == 1 and "Invalid project ID" in result.stderr


def test_cli_help():
    result = CliRunner().invoke(app, ["--help"])
    assert result.exit_code == 0 and "series" in result.stdout


def test_cli_json_preserves_unicode_through_windows_ascii_pipes(monkeypatch):
    label = "Côte d’Ivoire − source label"
    monkeypatch.setattr(ResearchService, "healthcheck", lambda self: Result(data={"label": label}))
    result = CliRunner().invoke(app, ["healthcheck"])
    assert result.exit_code == 0
    assert result.stdout.isascii()
    assert json.loads(result.stdout)["data"]["label"] == label
