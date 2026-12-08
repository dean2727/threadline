"""Which folders on this Mac hold the code a day's intentions are about.

Two sources, merged by folder: the repositories Threadline has seen you work in
(thread roots, passed in from the logged request), and, if it exists, the
project registry Kairos keeps (``~/.kairos/registry.toml``), which adds the
names and aliases you say out loud. Only names, aliases, keywords and paths are
read from the registry; nothing else in it leaves this function.
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any

MAX_PROJECTS = 24


def _registry_file() -> Path:
    return Path(os.environ.get("THREADLINE_PROJECT_REGISTRY") or "~/.kairos/registry.toml").expanduser()


def _dirs(paths: list[str]) -> list[str]:
    out = []
    for raw in paths:
        p = Path(raw).expanduser()
        if p.is_dir() and str(p) not in out:
            out.append(str(p))
    return out


def discover(roots: list[str], registry: Path | None = None) -> list[dict[str, Any]]:
    """Projects as ``{name, aliases, keywords, paths}``; every path is a folder that exists."""
    projects: list[dict[str, Any]] = []
    path = registry or _registry_file()
    try:
        entries = tomllib.loads(path.read_text()).get("project", []) if path.is_file() else []
    except OSError, ValueError:
        entries = []
    for e in entries:
        if not isinstance(e, dict) or not e.get("name"):
            continue
        paths = _dirs([str(x) for x in e.get("paths", [])])
        if paths:
            projects.append(
                {
                    "name": str(e["name"]),
                    "aliases": [str(a) for a in e.get("aliases", [])][:8],
                    "keywords": [str(k) for k in e.get("keywords", [])][:8],
                    "paths": paths,
                }
            )

    def owner(folder: str) -> dict[str, Any] | None:
        return next(
            (p for p in projects if any(folder == d or folder.startswith(d.rstrip("/") + "/") for d in p["paths"])),
            None,
        )

    for root in _dirs(roots):
        if owner(root) is not None:
            continue  # already inside a registered project's folder
        name = Path(root).name
        same = next((p for p in projects if p["name"].casefold() == name.casefold()), None)
        if same is not None:
            same["paths"].append(root)
        else:
            projects.append({"name": name, "aliases": [], "keywords": [], "paths": [root]})
    return projects[:MAX_PROJECTS]
