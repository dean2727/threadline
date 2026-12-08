"""Claude Code hook shim. Standard library only; never imports threadline.

Claude Code runs this for each hook event with the event's JSON on stdin. It
forwards the event to the daemon over its Unix socket and prints the daemon's
hook reply, if any, as the hook's output. If the daemon can't be reached in
time, it saves the event to the spool for the daemon to pick up later.

It never slows or breaks the agent: every failure is swallowed, it always exits
0, and it prints nothing but a JSON reply (plain stdout from UserPromptSubmit
would be added to the agent's context).
"""

import json
import os
import socket
import sys
import uuid
from datetime import UTC, datetime
from http.client import HTTPConnection

# Seconds to wait for the daemon. Only UserPromptSubmit waits for a reply that
# matters; the other events are installed with "async": true.
DEADLINES = {"UserPromptSubmit": 0.15}
DEFAULT_DEADLINE = 1.0


def _home():
    return os.path.expanduser(os.environ.get("THREADLINE_HOME") or "~/.threadline")


class _UnixHTTPConnection(HTTPConnection):
    def __init__(self, path, timeout):
        super().__init__("localhost", timeout=timeout)
        self._path = path

    def connect(self):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(self._path)
        self.sock = sock


def _spool(home, observation_id, data):
    spool = os.path.join(home, "spool")
    os.makedirs(spool, mode=0o700, exist_ok=True)
    final = os.path.join(spool, observation_id + ".json")
    tmp = os.path.join(spool, "." + observation_id + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, data)
    finally:
        os.close(fd)
    os.replace(tmp, final)


def main(argv):
    if os.environ.get("THREADLINE_INTERNAL"):
        return  # Threadline's own planning runs are not your work: never recorded
    harness = argv[1] if len(argv) > 1 else "claude-code"
    try:
        payload = json.loads(sys.stdin.buffer.read() or b"{}")
    except ValueError:
        return
    if not isinstance(payload, dict):
        return
    home = _home()
    observation_id = str(uuid.uuid7())
    body = {
        "observation_id": observation_id,
        "received_at": datetime.now(UTC).isoformat(),
        "harness": harness,
        "config_dir": os.environ.get("CLAUDE_CONFIG_DIR"),
        "payload": payload,
    }
    data = json.dumps(body).encode()
    deadline = DEADLINES.get(str(payload.get("hook_event_name")), DEFAULT_DEADLINE)
    try:
        conn = _UnixHTTPConnection(os.path.join(home, "run", "daemon.sock"), deadline)
        conn.request("POST", "/v1/hooks/" + harness, data, {"Content-Type": "application/json"})
        resp = conn.getresponse()
        raw = resp.read()
        if resp.status != 200:
            raise OSError(f"daemon answered {resp.status}")
        reply = json.loads(raw).get("hook_output")
    except Exception:
        try:
            _spool(home, observation_id, data)
        except Exception:
            pass
        return
    if reply:
        sys.stdout.write(json.dumps(reply))


if __name__ == "__main__":
    try:
        main(sys.argv)
    except BaseException:
        pass
    sys.exit(0)
