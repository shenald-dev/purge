"""Tests for v3.0 CLI surface: MCP subcommand and --fail-over CI gate."""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from purge.cli import app

runner = CliRunner()


@pytest.fixture()
def workspace(tmp_path: Path) -> Path:
    node_root = tmp_path / "web"
    node_root.mkdir()
    (node_root / "package.json").write_text("{}", encoding="utf-8")
    nm = node_root / "node_modules"
    nm.mkdir()
    (nm / "pkg_a").write_text("x" * 300, encoding="utf-8")
    return tmp_path


class TestFailOverGate:
    def test_fail_over_exceed_threshold_exits_2(self, workspace: Path):
        result = runner.invoke(app, ["scan", str(workspace), "--no-zombies", "--fail-over", "1B"])
        assert result.exit_code == 2
        assert "Bloat gate exceeded" in result.output

    def test_fail_over_under_threshold_exits_0(self, workspace: Path):
        result = runner.invoke(app, ["scan", str(workspace), "--no-zombies", "--fail-over", "10GB"])
        assert result.exit_code == 0

    def test_fail_over_invalid_threshold_ignored(self, workspace: Path):
        result = runner.invoke(app, ["scan", str(workspace), "--no-zombies", "--fail-over", "nonsense"])
        assert result.exit_code == 0

    def test_fail_over_with_json_still_reports(self, workspace: Path):
        result = runner.invoke(
            app, ["scan", str(workspace), "--no-zombies", "--json", "--fail-over", "1B"]
        )
        assert result.exit_code == 2
        # JSON payload was emitted before the gate verdict
        assert '"total_artifacts"' in result.output


class TestMcpSubcommand:
    def test_mcp_missing_package_reports_error(self, monkeypatch):
        """Simulate an environment without the mcp SDK installed."""
        import importlib.abc
        import sys

        # Remove the real mcp packages and purge.mcp_server from the cache
        for mod in list(sys.modules):
            if mod == "mcp" or mod.startswith("mcp.") or mod == "purge.mcp_server":
                monkeypatch.delitem(sys.modules, mod, raising=False)

        class _BlockMcp(importlib.abc.MetaPathFinder):
            """Raise ImportError for any 'mcp*' import, like an absent SDK."""

            def find_spec(self, fullname, path=None, target=None):  # noqa: ANN001
                if fullname == "mcp" or fullname.startswith("mcp."):
                    raise ImportError(f"No module named '{fullname}'")
                return None

        finder = _BlockMcp()
        monkeypatch.syspath_prepend(str(Path(__file__).parent))
        import purge.cli  # ensure the app object exists in this process

        # Prepend our blocker to the meta path so it wins over the real loader
        monkeypatch.setattr(sys, "meta_path", [finder, *sys.meta_path])

        result = runner.invoke(purge.cli.app, ["mcp"])
        assert result.exit_code == 1
        assert "purge-reaper[mcp]" in result.output

    def test_mcp_rejects_bad_transport(self):
        result = runner.invoke(app, ["mcp", "--transport", "ftp"])
        assert result.exit_code == 1
        assert "Unsupported transport" in result.output

    def test_mcp_help_shows_options(self):
        result = runner.invoke(app, ["mcp", "--help"])
        assert result.exit_code == 0
        assert "stdio" in result.output
        assert "streamable-http" in result.output


class TestVersionBump:
    def test_version_reports_3(self):
        result = runner.invoke(app, ["--version"])
        assert result.exit_code == 0
        assert "3.0.0" in result.output


class TestCliFlagAndCallbackFixes:
    def test_no_args_invokes_default_scan(self, workspace: Path, monkeypatch):
        monkeypatch.chdir(workspace)
        result = runner.invoke(app, [])
        assert result.exit_code == 0
        assert "Reclaimable Bloat Targets" in result.output

    def test_scan_no_git_aware_honored(self, workspace: Path):
        import json
        import subprocess

        subprocess.run(["git", "init", "-q"], cwd=str(workspace), check=True)
        result = runner.invoke(
            app, ["scan", str(workspace), "--no-git-aware", "--no-zombies", "--json"]
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["total_artifacts"] >= 1
        assert all(a["is_git_repo"] is False for a in data["artifacts"])

    def test_clean_auto_min_score_zero_honored(self, workspace: Path):
        import json

        result = runner.invoke(
            app,
            ["clean", str(workspace), "--auto", "--min-score", "0", "--dry-run", "--json"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["deleted_artifacts_count"] >= 1

    def test_vault_restore_missing_json(self, tmp_path: Path, monkeypatch):
        import json

        monkeypatch.setattr("purge.core.vault.DEFAULT_VAULT_ROOT", tmp_path / "vault")
        result = runner.invoke(app, ["vault", "restore", "nonexistent", "--json"])
        assert result.exit_code == 1
        data = json.loads(result.output)
        assert "not found" in data["error"]
