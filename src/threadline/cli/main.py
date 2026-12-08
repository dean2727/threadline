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
hooks_app = typer.Typer(no_args_is_help=True, help="Install or remove Threadline's hooks in Claude Code and Codex.")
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


@app.command()
def evals() -> None:
    """Threadline's rankings and judges, scored against your labels."""
    from threadline.evals import report
    from threadline.projections.state import fold_all

    state = fold_all(_reader(_paths()).read())
    table = Table("eval", "labels", "score", "what it measures")
    for e in report(state):
        table.add_row(e.name, str(e.n), "-" if e.value is None else f"{e.value:g}", e.detail)
    console.print(table)
    console.print("[dim]Label readings in the queue (worth reasoning through?) and grades in Review (fair?).[/]")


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


@hooks_app.command("codex")
def hooks_codex(
    apply: Annotated[bool, typer.Option(help="Write the changes. Without it, only show them.")] = False,
    remove: Annotated[bool, typer.Option(help="Remove Threadline's Codex hooks instead.")] = False,
) -> None:
    """Add Threadline's hooks to Codex (~/.codex/hooks.json)."""
    from threadline.adapters.codex import install as codex

    plan = codex.uninstall(apply=apply) if remove else codex.install(apply=apply)
    changed = plan.remove if remove else plan.add
    if not changed:
        console.print(f"[dim]unchanged[/] {plan.settings_path}")
    else:
        verb = "updated" if apply else "would update"
        console.print(f"{verb} {plan.settings_path}: {'remove' if remove else 'add'} {', '.join(changed)}")
    if not apply:
        console.print("[dim]Dry run. Add --apply to write; the file is backed up first.[/]")
    elif changed and not remove:
        console.print("Codex asks you to trust new hooks: approve Threadline's entries the next time it asks.")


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
    from threadline.llm.client import ClaudeClient

    src = ClaudeClient(paths.home).source()
    console.print(
        f"[green]✓[/] Claude: {src}"
        if src
        else "[yellow]![/] no Claude: analyzers use rule-based fallbacks, nothing reads your code, and grading "
        "waits. Sign in to Claude Code (`claude`), or save an API key (`threadline llm set-key`)"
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
    from threadline.adapters.codex import install as codex

    if codex.hooks_file().parent.is_dir():
        have = codex.present()
        missing = [e for e, v in have.items() if not v]
        console.print(
            f"[green]✓[/] Codex: hooks all present ({codex.hooks_file()})"
            if not missing
            else f"[yellow]![/] Codex: hooks missing {', '.join(missing)}: `threadline hooks codex --apply`"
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


URL = "http://threadline.localhost:47821"


@app.command("open")
def open_ui() -> None:
    """Open the day view in your browser."""
    import webbrowser

    if not _daemon_health(_paths()):
        console.print("[yellow]The daemon isn't answering yet;[/] the page will load once it is.")
    webbrowser.open(URL)
    console.print(f"Opened {URL}")


@app.command()
def supervise() -> None:
    """Run the daemon and keep it current: restart on code changes, rebuild the UI, recover from crashes."""
    from threadline.runtime.supervise import run

    run()


service_app = typer.Typer(no_args_is_help=True, help="The always-on background service (launchd).")
app.add_typer(service_app, name="service")
PLIST = Path("~/Library/LaunchAgents/dev.threadline.daemon.plist").expanduser()
LABEL = "dev.threadline.daemon"


@service_app.command("install")
def service_install() -> None:
    """Run Threadline at login, always on, updating itself when the code changes."""
    import os
    import shutil
    import subprocess
    import sys
    from xml.sax.saxutils import escape

    repo = Path(__file__).resolve().parents[3]
    logs = _paths().home / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    tools = [shutil.which(t) for t in ("pnpm", "node", "uv")]
    path = ":".join(
        dict.fromkeys(
            [
                *(str(Path(t).parent) for t in tools if t),
                "/opt/homebrew/bin",
                "/usr/local/bin",
                "/usr/bin",
                "/bin",
                "/usr/sbin",
                "/sbin",
            ]
        )
    )
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    PLIST.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>{LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>{escape(sys.executable)}</string>
    <string>-m</string>
    <string>threadline.cli.main</string>
    <string>supervise</string>
  </array>
  <key>WorkingDirectory</key><string>{escape(str(repo))}</string>
  <key>EnvironmentVariables</key>
  <dict><key>PATH</key><string>{escape(path)}</string></dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>10</integer>
  <key>ProcessType</key><string>Background</string>
  <key>StandardOutPath</key><string>{escape(str(logs / "daemon.log"))}</string>
  <key>StandardErrorPath</key><string>{escape(str(logs / "daemon.log"))}</string>
</dict>
</plist>
""")
    domain = f"gui/{os.getuid()}"
    import time

    subprocess.run(["launchctl", "bootout", f"{domain}/{LABEL}"], capture_output=True)
    # bootout returns before the old job is gone; bootstrapping too early fails (error 5).
    for _ in range(50):
        if subprocess.run(["launchctl", "print", f"{domain}/{LABEL}"], capture_output=True).returncode != 0:
            break
        time.sleep(0.2)
    r = subprocess.run(["launchctl", "bootstrap", domain, str(PLIST)], capture_output=True, text=True)
    if r.returncode != 0:
        console.print(f"[red]launchctl bootstrap failed:[/] {r.stderr.strip()}")
        raise typer.Exit(1)
    console.print(f"Installed. Threadline runs at login and updates itself when the code changes. Open {URL}")


phone_app = typer.Typer(no_args_is_help=True, help="Open Threadline on your phone, over Tailscale.")
app.add_typer(phone_app, name="phone")
PHONE_PORT = 8443  # the tailnet name's root (443) is left for other apps


def _tailscale(*args: str, check: bool = True) -> str:
    import shutil
    import subprocess

    exe = shutil.which("tailscale") or "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
    try:
        r = subprocess.run([exe, *args], capture_output=True, text=True, timeout=30)
    except FileNotFoundError:
        console.print("[red]Tailscale isn't installed.[/] Install it from https://tailscale.com/download and sign in.")
        raise typer.Exit(1) from None
    if check and r.returncode != 0:
        console.print(f"[red]tailscale {' '.join(args)} failed:[/] {(r.stderr or r.stdout).strip()}")
        raise typer.Exit(1)
    return r.stdout


def _tailnet() -> tuple[str, str]:
    """This Mac's tailnet name and the login it's signed in with."""
    s = json.loads(_tailscale("status", "--json"))
    if s.get("BackendState") != "Running":
        console.print("[red]Tailscale isn't connected.[/] Open Tailscale on this Mac and sign in.")
        raise typer.Exit(1)
    me = s["Self"]
    name = me["DNSName"].rstrip(".")
    if not s.get("CertDomains"):
        console.print(
            "[red]HTTPS certificates are off for your tailnet.[/] Turn on MagicDNS and HTTPS Certificates "
            "under DNS in the Tailscale admin console (https://login.tailscale.com/admin/dns), then run this again."
        )
        raise typer.Exit(1)
    return name, s["User"][str(me["UserID"])]["LoginName"]


@phone_app.command("on")
def phone_on() -> None:
    """Serve the day view to your own tailnet devices at https://<this mac>.ts.net:8443."""
    import os

    name, login = _tailnet()
    paths = _paths()
    paths.ensure()
    host = f"{name}:{PHONE_PORT}"
    fd = os.open(paths.phone, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.write(fd, json.dumps({"host": host, "logins": [login]}, indent=2).encode())
    os.close(fd)
    _tailscale("serve", "--bg", f"--https={PHONE_PORT}", "http://127.0.0.1:47821")
    console.print(f"""Threadline is on your tailnet (only your own signed-in devices can open it):

  [bold]https://{host}[/]

On your phone, with Tailscale on:
  1. Open that address in Safari.
  2. Share → Add to Home Screen. It opens full screen, like an app.
""")


@phone_app.command("off")
def phone_off() -> None:
    """Stop serving the day view on your tailnet."""
    _tailscale("serve", f"--https={PHONE_PORT}", "off", check=False)
    _paths().phone.unlink(missing_ok=True)
    console.print("Off. The day view is back to this Mac only.")


@phone_app.command("status")
def phone_status() -> None:
    """Show whether the phone address is on."""
    paths = _paths()
    if not paths.phone.exists():
        console.print("Off. Run [bold]threadline phone on[/] to open Threadline on your phone.")
        return
    host = json.loads(paths.phone.read_text())["host"]
    served = f":{PHONE_PORT}" in _tailscale("serve", "status", check=False)
    console.print(
        f"On: https://{host}"
        if served
        else f"[yellow]Recorded {host}, but Tailscale isn't serving it.[/] Run [bold]threadline phone on[/] again."
    )


@service_app.command("uninstall")
def service_uninstall() -> None:
    """Stop the background service and don't start it at login."""
    import os
    import subprocess

    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], capture_output=True)
    PLIST.unlink(missing_ok=True)
    console.print("Stopped and removed. Hooks keep saving events to the spool until you start it again.")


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
