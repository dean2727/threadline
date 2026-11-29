"""Finds the repository root and branch for a working directory.

Live hooks read the branch from git's HEAD file, with no subprocess. Imported
transcripts supply the branch Claude Code recorded, since the checkout may have
moved on since.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from threadline.contracts.facts.agent import Workspace
from threadline.domain.threads import DETACHED


@lru_cache(maxsize=4096)
def find_root(cwd: str) -> str | None:
    if not cwd:
        return None
    p = Path(cwd)
    for d in (p, *p.parents):
        try:
            if (d / ".git").exists():
                return str(d)
        except OSError:
            return None
    return None


def read_branch(root: str) -> str:
    try:
        git = Path(root) / ".git"
        gitdir = git
        if git.is_file():
            line = git.read_text().strip()
            if line.startswith("gitdir:"):
                gitdir = (Path(root) / line.split(":", 1)[1].strip()).resolve()
        head = (gitdir / "HEAD").read_text().strip()
    except OSError:
        return ""
    if head.startswith("ref: refs/heads/"):
        return head.removeprefix("ref: refs/heads/")
    return DETACHED


def resolve(cwd: str, branch_hint: str | None = None) -> Workspace:
    root = find_root(cwd)
    if root is None:
        return Workspace(root=cwd, branch=branch_hint or "", cwd=cwd)
    branch = branch_hint if branch_hint is not None else read_branch(root)
    return Workspace(root=root, branch=branch, cwd=cwd)
