"""The ``threadline`` command."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Annotated, Any

import httpx
import typer
from rich.console import Console
from rich.table import Table

from threadline.config import Paths
from threadline.contracts.envelope import Stored

app = typer.Typer(no_args_is_help=True, add_completion=False, help="Threadline: a local daemon for your attention.")
hooks_app = typer.Typer(no_args_is_help=True, help="Install or remove Threadline's Claude Code hooks.")
import_app = typer.Typer(no_args_is_help=True, help="Import history as historical facts.")
metrics_app = typer.Typer(no_args_is_help=True, help="Logged signals.")
app.add_typer(hooks_app, name="hooks")
app.add_typer(import_app, name="import")
app.add_typer(metrics_app, name="metrics")
console = Console()


def _paths() -> Paths:
    return Paths.default()


def _client(paths: Paths, timeout: float = 5.0) -> httpx.Client:
    return httpx.Client(
        transport=httpx.HTTPTransport(uds=str(paths.socket)), base_url="http://threadline", timeout=timeout
    )


def _daemon_health(paths: Paths) -> dict[str, Any] | None:
    if not paths.socket.exists():
        return None
    try:
        with _client(paths, 1.0) as c:
            return c.get("/v1/health").json()
    except httpx.HTTPError:
        return None


def _reader(paths: Paths):
    from threadline.log.sqlite import SqliteEventStore

    if not paths.db.exists():
        console.print(f"[yellow]No log yet at {paths.db}.[/] Start the daemon or run an import first.")
        raise typer.Exit(1)
    return SqliteEventStore(paths.db, readonly=True)


@app.command()
def daemon() -> None:
    """Run the daemon in the foreground (launchd runs this)."""
    import logging

    from threadline.runtime.app import serve
    from threadline.runtime.locking import WriterBusy

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    paths = _paths()
    try:
        asyncio.run(serve(paths))
    except WriterBusy:
        console.print("[red]Another Threadline writer is running[/] (the daemon, or an import).")
        raise typer.Exit(1) from None


@app.command()
def status() -> None:
    """Is the daemon up, and what does the log hold?"""
    paths = _paths()
    h = _daemon_health(paths)
    if h:
        console.print(
            f"[green]daemon up[/] pid {h['pid']} · {h['last_seq']} events · {h['sessions']} sessions · "
            f"{h['threads']} threads · {h['spooled']} spooled"
        )
    else:
        console.print("[yellow]daemon not running[/]")
        if paths.db.exists():
            console.print(f"log: {_reader(paths).count()} events at {paths.db}")


def _summary(s: Stored) -> str:
    p = s.payload.model_dump(exclude_none=True)
    for noisy in ("workspace", "harness", "text_hash", "message_hash"):
        p.pop(noisy, None)
    return json.dumps(p, default=str)[:120]


@app.command()
def tail(
    n: Annotated[int, typer.Option("-n", help="How many recent events.")] = 30,
    follow: Annotated[bool, typer.Option("--follow", "-f")] = False,
    all_: Annotated[bool, typer.Option("--all", help="Include clock ticks.")] = False,
) -> None:
    """Show the most recent events."""
    store = _reader(_paths())
    last = max(0, store.last_seq() - (n if all_ else n * 10))

    def show(after: int) -> int:
        rows = [s for s in store.read(after) if all_ or s.type != "clock.tick"]
        for s in rows[-n:] if not follow or after == last else rows:
            console.print(
                f"[dim]{s.seq:>7}[/] {s.recorded_at.astimezone():%m-%d %H:%M:%S} "
                f"[cyan]{s.event.kind.value[:6]:6}[/] {s.arrival.value[:4]:4} {s.type:24} "
                f"[dim]{(s.event.thread_id or '-')[:14]:14}[/] {_summary(s)}"
            )
        return store.last_seq()

    after = show(last)
    while follow:
        time.sleep(0.5)
        after = show(after) if store.last_seq() > after else after


@import_app.command("claude-code")
def import_claude_code(
    source: Annotated[Path, typer.Option("--from", help="A Claude Code projects folder.")] = Path("~/.claude/projects"),
) -> None:
    """Import Claude Code transcripts. Safe to repeat: known prompts and turns add nothing."""
    from threadline.runtime.app import open_writer
    from threadline.runtime.locking import WriterBusy

    paths, source = _paths(), source.expanduser()
    if _daemon_health(paths):
        with _client(paths, timeout=3600) as c:
            totals = c.post("/v1/import/claude-code", json={"source_dir": str(source)}).json()
    else:
        totals = {"files": 0, "events_new": 0, "events_known": 0, "skipped_lines": 0}
        try:
            with open_writer(paths) as service, console.status("importing"):
                for r in service.import_claude_code(str(source)):
                    totals["files"] += 1
                    totals["events_new"] += r.new
                    totals["events_known"] += r.known
                    totals["skipped_lines"] += r.skipped_lines
        except WriterBusy:
            console.print("[red]The daemon holds the log but isn't answering.[/] Try again in a moment.")
            raise typer.Exit(1) from None
    console.print(
        f"{totals['files']} files · {totals['events_new']} new events · {totals['events_known']} already known · "
        f"{totals['skipped_lines']} unreadable lines"
    )


@app.command()
def replay(check: Annotated[bool, typer.Option(help="Rebuild twice and compare.")] = False) -> None:
    """Rebuild state from the log. No LLM calls."""
    from threadline.replay.rebuild import rebuild

    r = rebuild(_reader(_paths()), check=check)
    msg = (
        f"rebuilt {r.events} events in {r.seconds}s · {len(r.state.sessions)} sessions · {len(r.state.threads)} threads"
    )
    if check:
        msg += " · deterministic" if r.deterministic else " · [red]NOT deterministic[/]"
    console.print(msg)
    if check and not r.deterministic:
        raise typer.Exit(1)


@metrics_app.command("thread-changes")
def thread_changes(last: Annotated[int, typer.Option(help="Show the last N days.")] = 30) -> None:
    """How often your next prompt went to a different thread, per workday.

    From transcripts and hooks this is all that can be seen: it can't show
    glances at other sessions, reading their responses, or a lost train of thought.
    """
    from threadline.metrics.switching import prompt_thread_changes

    rows = prompt_thread_changes(_reader(_paths()).read())[-last:]
    table = Table("workday", "prompts", "threads", "sessions", "thread changes", "per 10 prompts")
    for r in rows:
        table.add_row(
            r.day.isoformat(),
            str(r.prompts),
            str(r.threads),
            str(r.sessions),
            str(r.changes),
            f"{r.changes_per_10_prompts:.1f}",
        )
    console.print(table)
    console.print("[dim]A thread change: the next prompt, by time, went to a different repository or branch.[/]")


@hooks_app.command("install")
def hooks_install(
    apply: Annotated[bool, typer.Option(help="Write the changes. Without it, only show them.")] = False,
    retention_days: Annotated[int | None, typer.Option(help="Also set cleanupPeriodDays.")] = None,
) -> None:
    """Add Threadline's hooks to every Claude config folder."""
    from threadline.adapters.claude_code import install

    for d in install.config_dirs():
        plan = install.install(d, apply=apply, retention_days=retention_days, threadline_home=_paths().home)
        verb = "updated" if apply else "would update"
        if not plan.changes:
            console.print(f"[dim]unchanged[/] {plan.settings_path}")
            continue
        detail = ", ".join(plan.add + (["statusLine (wrapped)"] if plan.status_line else []))
        if plan.retention:
            detail += f"; cleanupPeriodDays {plan.retention[0]} -> {plan.retention[1]}"
        console.print(f"{verb} {plan.settings_path}: {detail}")
    if not apply:
        console.print("[dim]Dry run. Add --apply to write; each file is backed up first.[/]")


@hooks_app.command("uninstall")
def hooks_uninstall(apply: Annotated[bool, typer.Option(help="Write the changes.")] = False) -> None:
    """Remove Threadline's hooks from every Claude config folder."""
    from threadline.adapters.claude_code import install

    for d in install.config_dirs():
        plan = install.uninstall(d, apply=apply)
        if plan.remove:
            console.print(
                f"{'updated' if apply else 'would update'} {plan.settings_path}: remove {', '.join(plan.remove)}"
            )
        else:
            console.print(f"[dim]unchanged[/] {plan.settings_path}")
    if not apply:
        console.print("[dim]Dry run. Add --apply to write.[/]")


@app.command()
def doctor() -> None:
    """Check the daemon, the spool, and the hooks in every Claude config folder."""
    from threadline.adapters.claude_code import install
    from threadline.log import spool

    paths = _paths()
    ok = True
    h = _daemon_health(paths)
    console.print(("[green]✓[/] daemon up" if h else "[red]✗[/] daemon not running") + f"  ({paths.socket})")
    ok &= bool(h)
    from threadline.llm.client import credentials_source

    src = credentials_source(paths.home)
    console.print(
        f"[green]✓[/] Claude credentials: {src}"
        if src
        else "[yellow]![/] no Claude credentials: analyzers use rule-based fallbacks and grading waits "
        "(`threadline llm set-key`)"
    )
    if h and h.get("pending_analyses"):
        console.print(f"[yellow]![/] {h['pending_analyses']} analyses waiting")
    pending = spool.pending(paths.spool)
    console.print(("[green]✓[/]" if not pending else "[yellow]![/]") + f" spool: {len(pending)} waiting")
    for d in install.config_dirs():
        path = d / "settings.json"
        data = json.loads(path.read_text()) if path.exists() else {}
        have = install.present(data)
        missing = [e for e, v in have.items() if not v]
        mark = "[green]✓[/]" if not missing else "[red]✗[/]"
        ok &= not missing
        retention = data.get("cleanupPeriodDays", "unset (30 days)")
        console.print(
            f"{mark} {d}: hooks {'all present' if not missing else 'missing ' + ', '.join(missing)}; "
            f"cleanupPeriodDays {retention}"
        )
    raise typer.Exit(0 if ok else 1)


llm_app = typer.Typer(no_args_is_help=True, help="Claude credentials for the analyzers.")
criteria_app = typer.Typer(no_args_is_help=True, help="The stop or rebuild criteria.")
app.add_typer(llm_app, name="llm")
app.add_typer(criteria_app, name="criteria")


def _act(action: dict[str, Any]) -> None:
    """Send one of your inputs to the daemon, or write it locally if it's down."""
    import uuid

    from threadline.runtime.app import open_writer

    action = {"action_id": str(uuid.uuid7()), **action}
    paths = _paths()
    if _daemon_health(paths):
        with _client(paths) as c:
            r = c.post("/v1/act", json=action)
            if r.status_code != 200:
                console.print(f"[red]{r.json().get('error')}[/]")
                raise typer.Exit(1)
        return
    with open_writer(paths) as service:
        service.act(action, via="cli")


@app.command("open")
def open_ui() -> None:
    """Open the day view in your browser."""
    import webbrowser

    from threadline.runtime.app import UI_PORT, ui_token

    paths = _paths()
    if not _daemon_health(paths):
        console.print("[red]The daemon isn't running.[/] Start it first (see `threadline doctor`).")
        raise typer.Exit(1)
    url = f"http://127.0.0.1:{UI_PORT}/login?t={ui_token(paths)}"
    webbrowser.open(url)
    console.print(f"Opened http://127.0.0.1:{UI_PORT}")


@app.command()
def grow(off: Annotated[bool, typer.Option("--off")] = False) -> None:
    """Turn growth mode on (or off) for the thread you prompted last.

    In a session you can also start a prompt with ";;" (on), ";;r" (reveal) or ";;off".
    """
    paths = _paths()
    h = _daemon_health(paths)
    from threadline.log.sqlite import SqliteEventStore
    from threadline.replay.rebuild import rebuild

    state = rebuild(SqliteEventStore(paths.db, readonly=True)).state
    if state.focus is None:
        console.print("[yellow]No recent prompt to attach growth mode to.[/] Start a prompt with ;; instead.")
        raise typer.Exit(1)
    _act({"type": "mode.toggled", "thread_id": state.focus.thread_id, "on": not off, "via": "cli"})
    label = state.threads[state.focus.thread_id].label
    console.print(
        f"growth mode {'off' if off else 'on'} for {label}" + ("" if h else " (daemon down: recorded locally)")
    )


@criteria_app.command("register")
def criteria_register(path: Path) -> None:
    """Register the stop or rebuild criteria. Days before this never enter the comparison."""
    import hashlib

    if not path.is_file():
        console.print(f"[red]No such file:[/] {path}")
        raise typer.Exit(1)
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    _act({"type": "criteria.registered", "path": str(path.resolve()), "sha256": sha})
    console.print(f"registered {path} ({sha[:12]}). From now on one weekday a week is drawn as a comparison day.")


@llm_app.command("set-key")
def llm_set_key() -> None:
    """Save an Anthropic API key for the daemon (read from stdin, stored with mode 600)."""
    import getpass
    import os
    import sys

    key = sys.stdin.readline().strip() if not sys.stdin.isatty() else getpass.getpass("Anthropic API key: ").strip()
    if not key.startswith("sk-"):
        console.print("[red]That doesn't look like an Anthropic API key.[/]")
        raise typer.Exit(1)
    d = _paths().home / "secrets"
    d.mkdir(parents=True, exist_ok=True)
    d.chmod(0o700)
    fd = os.open(d / "anthropic_api_key", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.write(fd, key.encode())
    os.close(fd)
    console.print("saved. Waiting analyses resume within ten minutes, or restart the daemon.")


if __name__ == "__main__":
    app()
