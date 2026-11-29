"""Versioned files: analyzer prompts, session text and the reflection bank.

``versions.lock`` records the hash of every file. A file that is in the lock
may never change: a new wording is a new version (a new file, or a new
question ID). ``python -m threadline.versioned --add`` adds new files to the
lock and refuses to rewrite an existing entry.
"""

from __future__ import annotations

import hashlib
import json
import sys
import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOCK = ROOT / "versions.lock"
GLOBS = ("prompts/**/*.md", "questions/*.toml")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def files() -> dict[str, str]:
    out = {}
    for pattern in GLOBS:
        for p in sorted(ROOT.glob(pattern)):
            out[str(p.relative_to(ROOT))] = _sha(p)
    return out


def problems() -> list[str]:
    locked = json.loads(LOCK.read_text()) if LOCK.exists() else {}
    current = files()
    out = [
        f"{f} changed after it was locked: make a new version instead"
        for f, h in locked.items()
        if f in current and current[f] != h
    ]
    out += [f"{f} is not in versions.lock" for f in current if f not in locked]
    out += [f"{f} is locked but missing" for f in locked if f not in current]
    return out


def add_to_lock() -> list[str]:
    locked = json.loads(LOCK.read_text()) if LOCK.exists() else {}
    added = []
    for f, h in files().items():
        if f in locked and locked[f] != h:
            raise SystemExit(f"refusing to rewrite the lock entry for {f}: make a new version instead")
        if f not in locked:
            locked[f] = h
            added.append(f)
    LOCK.write_text(json.dumps(locked, indent=2, sort_keys=True) + "\n")
    return added


@cache
def prompt(analyzer: str, version: str) -> tuple[str, str]:
    path = ROOT / "prompts" / "analyzers" / analyzer / f"{version}.md"
    return path.read_text(), _sha(path)


@cache
def session_sections(name: str, version: str) -> dict[str, str]:
    text = (ROOT / "prompts" / "session" / name / f"{version}.md").read_text()
    sections: dict[str, str] = {}
    current = None
    for line in text.splitlines():
        if line.startswith("## "):
            current = line[3:].strip()
            sections[current] = ""
        elif current is not None:
            sections[current] += line + "\n"
    return {k: v.strip() for k, v in sections.items()}


@dataclass(frozen=True)
class Question:
    id: str
    cadence: str
    text: str
    scale: tuple[str, ...] = ()
    kind: str = "choice"  # choice, text, multi, exercise
    only_if: str | None = None


@cache
def bank() -> dict[str, Question]:
    out: dict[str, Question] = {}
    for path in sorted((ROOT / "questions").glob("*.toml")):
        cadence = path.stem
        for q in tomllib.loads(path.read_text())["question"]:
            out[q["id"]] = Question(
                id=q["id"],
                cadence=cadence,
                text=q["text"],
                scale=tuple(q.get("scale", ())),
                kind=q.get("kind", "choice"),
                only_if=q.get("only_if"),
            )
    return out


def ids(cadence: str, *, exclude: tuple[str, ...] = ()) -> tuple[str, ...]:
    return tuple(q.id for q in bank().values() if q.cadence == cadence and q.id not in exclude)


if __name__ == "__main__":
    if "--add" in sys.argv:
        print("\n".join(add_to_lock()) or "nothing new")
    else:
        issues = problems()
        print("\n".join(issues) or "lock ok")
        sys.exit(1 if issues else 0)
