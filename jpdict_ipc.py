"""Local messages to the running junjisho (Linux): single instance + `--lookup-selection` from a desktop shortcut.

A Unix domain socket (AF_UNIX only, no network) in $XDG_RUNTIME_DIR (per-user, mode 0700).
Messages: 1 JSON object per connection: {"cmd": "open"} or {"cmd": "lookup", "text": "..."}.
Windows uses a named mutex + tray window message instead (jpdict_app.pyw, jpdict_tray.py).

Inputs:  on_message(dict) callback (runs on the server thread: put it on a queue).
Outputs: Server (listen), send(msg) -> True if a running copy got it.
Usage:   srv = Server(cb); ok = srv.start()  (False: another copy runs)   |   send({"cmd": "open"})
"""
import json
import os
import pathlib
import socket
import threading

MAX_BYTES = 64 * 1024


def sock_path():
    base = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/junjisho-{os.getuid()}"
    os.makedirs(base, mode=0o700, exist_ok=True)
    return pathlib.Path(base) / "junjisho.sock"


def send(msg, timeout=2.0):
    """Send 1 message to the running copy. Return True if it was delivered."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect(str(sock_path()))
            s.sendall(json.dumps(msg, ensure_ascii=False).encode("utf-8"))
        return True
    except OSError:
        return False


class Server:
    def __init__(self, on_message):
        self.on_message = on_message
        self.path = sock_path()
        self.sock = None
        self.ok = False

    def start(self):
        """Listen. Return False if another junjisho already listens (then this copy should exit)."""
        if self.path.exists():
            if send({"cmd": "ping"}, timeout=0.5):
                return False
            self.path.unlink(missing_ok=True)          # stale socket from a crashed copy
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(str(self.path))
        os.chmod(self.path, 0o600)
        self.sock.listen(4)
        self.ok = True
        threading.Thread(target=self._run, daemon=True).start()
        return True

    def _run(self):
        while self.ok:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                conn.settimeout(2.0)
                data = b""
                try:
                    while len(data) < MAX_BYTES:
                        chunk = conn.recv(4096)
                        if not chunk:
                            break
                        data += chunk
                    msg = json.loads(data.decode("utf-8"))
                except (OSError, ValueError):
                    continue
            if isinstance(msg, dict) and msg.get("cmd") in ("open", "lookup"):
                self.on_message(msg)

    def stop(self):
        self.ok = False
        if self.sock:
            self.sock.close()
            self.path.unlink(missing_ok=True)
