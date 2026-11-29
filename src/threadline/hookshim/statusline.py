"""Claude Code status line. Standard library only; never imports threadline.

Runs the status command that was installed before Threadline (Orca's), with
the same input, and prints its output; then prints Threadline's line from the
status file the daemon keeps current. A file older than two minutes means the
daemon isn't running, and the line says so instead of showing a stale plan.
"""

import hashlib
import os
import subprocess
import sys
import time

STALE_S = 120


def _home():
    return os.path.expanduser(os.environ.get("THREADLINE_HOME") or "~/.threadline")


def original_command_file(home, config_dir):
    key = hashlib.sha256(os.path.realpath(config_dir).encode()).hexdigest()[:16]
    return os.path.join(home, "statusline", key + ".cmd")


def main():
    data = sys.stdin.buffer.read()
    home = _home()
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    try:
        with open(original_command_file(home, config_dir)) as fh:
            original = fh.read().strip()
    except OSError:
        original = ""
    if original:
        try:
            r = subprocess.run(original, shell=True, input=data, capture_output=True, timeout=5)
            out = r.stdout.decode("utf-8", "replace").rstrip("\n")
            if out:
                print(out)
        except Exception:
            pass
    path = os.path.join(home, "run", "status", "line.txt")
    try:
        age = time.time() - os.path.getmtime(path)
        with open(path) as fh:
            line = fh.read().strip()
    except OSError:
        age, line = None, ""
    if age is None or age > STALE_S:
        print("Threadline · not running")
    elif line:
        print(line)


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        pass
    sys.exit(0)
