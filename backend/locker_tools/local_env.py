"""Initialise local development settings without overwriting existing secrets.

A git worktree links its .env to the main checkout's instead: every checkout uses the same Compose database by
default, and a second DJANGO_SECRET_KEY would leave data encrypted by one checkout unreadable in another.
"""

import os
import secrets
import subprocess
import sys
from pathlib import Path


def main_checkout() -> Path | None:
    """Return the main checkout's directory when run at the root of a linked git worktree."""
    if not Path(".git").is_file():
        return None
    result = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir"],
        stdout=subprocess.PIPE, text=True, check=True,
    )
    git_dir, common_dir = (Path(line) for line in result.stdout.splitlines())
    return None if git_dir == common_dir else common_dir.parent


def link_to_main_checkout(checkout: Path) -> None:
    """Symlink this worktree's .env to the main checkout's; never reads or writes either file's content."""
    path = Path(".env")
    target = checkout / ".env"
    if not target.is_file():
        sys.exit(f"The main checkout has no .env file. Run `just env` in {checkout} first.")
    if path.is_symlink():
        if path.resolve() != target.resolve():
            sys.exit(".env in this worktree points elsewhere. Replace it with a symlink to the main checkout's .env.")
        return
    if path.exists():
        sys.exit(".env in this worktree is a separate file. Move it aside and re-run `just env` to create the symlink.")
    path.symlink_to(os.path.relpath(target))


def main() -> None:
    checkout = main_checkout()
    if checkout is not None:
        link_to_main_checkout(checkout)
        return
    path = Path(".env")
    if not path.exists():
        path.write_text(Path(".env.example").read_text())
    path.chmod(0o600)
    text = path.read_text()
    lines = text.splitlines()
    existing = {line.split("=", 1)[0]: line.split("=", 1)[1] for line in lines if "=" in line and not line.startswith("#")}
    additions = {
        "DJANGO_SECRET_KEY": secrets.token_urlsafe(48),
        "DJANGO_DEBUG": "true",
    }
    for key, value in additions.items():
        if key not in existing:
            lines.append(f"{key}={value}")
        elif not existing[key] or existing[key] == "change-me":
            lines = [f"{key}={value}" if line.startswith(f"{key}=") else line for line in lines]
    path.write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
