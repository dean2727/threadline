"""Thread identity. A thread is a workstream: a repository root and a branch.

It outlives any one agent session, because sessions are resumed, forked and
copied. Live events and imported transcripts must derive the same identity, so
the inputs are only the root and the branch name; finding the root on disk is
the adapter's job.
"""

from __future__ import annotations

import hashlib

DETACHED = "HEAD"


def thread_id(root: str, branch: str) -> str:
    digest = hashlib.sha256(f"{root}\0{branch}".encode()).hexdigest()
    return f"t_{digest[:12]}"


def thread_label(root: str, branch: str) -> str:
    name = root.rstrip("/").rsplit("/", 1)[-1] or root
    return f"{name}@{branch}" if branch else name
