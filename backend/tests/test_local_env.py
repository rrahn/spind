import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from locker_tools import local_env


@pytest.fixture
def standalone_checkout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(local_env, "main_checkout", lambda: None)


@pytest.mark.usefixtures("standalone_checkout")
@pytest.mark.parametrize("current_secret", [None, "", "change-me", "existing-private-setting"])
def test_local_setup_preserves_settings_and_initialises_secret(monkeypatch, capsys, current_secret):
    source = "POSTGRES_PASSWORD=synthetic-database-setting\n# keep this comment\n"
    if current_secret is not None:
        source += f"DJANGO_SECRET_KEY={current_secret}\n"
    config = MagicMock(spec=Path)
    config.exists.return_value = True
    config.read_text.return_value = source
    monkeypatch.setattr(local_env, "Path", lambda name: config)
    local_env.main()
    result = config.write_text.call_args.args[0]
    values = dict(line.split("=", 1) for line in result.splitlines() if "=" in line and not line.startswith("#"))
    assert values["POSTGRES_PASSWORD"] == "synthetic-database-setting"
    assert "# keep this comment" in result
    assert values["DJANGO_DEBUG"] == "true"
    if current_secret == "existing-private-setting":
        assert values["DJANGO_SECRET_KEY"] == current_secret
    else:
        assert len(values["DJANGO_SECRET_KEY"]) >= 48
    config.chmod.assert_called_once_with(0o600)
    assert capsys.readouterr().out == ""


@pytest.mark.usefixtures("standalone_checkout")
def test_local_setup_copies_template_when_missing(monkeypatch):
    config = MagicMock(spec=Path)
    config.exists.return_value = False
    template = MagicMock(spec=Path)
    template.read_text.return_value = "POSTGRES_PASSWORD=synthetic-template-setting\n"
    config.read_text.return_value = template.read_text.return_value
    monkeypatch.setattr(local_env, "Path", lambda name: config if name == ".env" else template)
    local_env.main()
    assert config.write_text.call_args_list[0].args[0] == template.read_text.return_value
    assert "DJANGO_SECRET_KEY=" in config.write_text.call_args.args[0]


class TestWorktreeSetup:
    @pytest.fixture
    def checkout(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        main, worktree = tmp_path / "main", tmp_path / "main" / ".worktrees" / "feature"
        worktree.mkdir(parents=True)
        monkeypatch.chdir(worktree)
        monkeypatch.setattr(local_env, "main_checkout", lambda: main)
        return main

    def test_links_the_main_checkouts_env_without_a_secret_of_its_own(self, checkout: Path) -> None:
        (checkout / ".env").write_text("DJANGO_SECRET_KEY=synthetic-main-setting\n")
        local_env.main()
        assert Path(".env").is_symlink()
        assert Path(".env").resolve() == (checkout / ".env").resolve()
        assert (checkout / ".env").read_text() == "DJANGO_SECRET_KEY=synthetic-main-setting\n"

    def test_keeps_an_existing_link(self, checkout: Path) -> None:
        (checkout / ".env").write_text("DJANGO_SECRET_KEY=synthetic-main-setting\n")
        local_env.main()
        local_env.main()
        assert Path(".env").is_symlink()

    def test_refuses_a_separate_env_file(self, checkout: Path) -> None:
        (checkout / ".env").write_text("DJANGO_SECRET_KEY=synthetic-main-setting\n")
        Path(".env").write_text("DJANGO_SECRET_KEY=synthetic-worktree-setting\n")
        with pytest.raises(SystemExit, match="separate file"):
            local_env.main()
        assert not Path(".env").is_symlink()

    def test_refuses_a_symlink_to_the_wrong_file(self, checkout: Path) -> None:
        (checkout / ".env").touch()
        other_env = checkout / "other.env"
        other_env.touch()
        Path(".env").symlink_to(other_env)
        with pytest.raises(SystemExit, match="points elsewhere"):
            local_env.main()
        assert Path(".env").resolve() == other_env.resolve()

    def test_asks_to_set_up_the_main_checkout_first(self, checkout: Path) -> None:
        with pytest.raises(SystemExit, match="main checkout has no .env"):
            local_env.main()
        assert not Path(".env").exists()


class TestMainCheckout:
    def test_finds_the_main_checkout_only_from_a_linked_worktree(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        main, worktree = tmp_path / "main", tmp_path / "main" / ".worktrees" / "feature"
        main.mkdir()
        git = ["git", "-c", "user.name=Synthetic", "-c", "user.email=synthetic@example.invalid", "-C", str(main)]
        subprocess.run([*git, "init", "-q"], check=True)
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "init"], check=True)
        subprocess.run([*git, "worktree", "add", "-q", str(worktree)], check=True)
        monkeypatch.chdir(main)
        assert local_env.main_checkout() is None
        monkeypatch.chdir(worktree)
        assert local_env.main_checkout() == main.resolve()
