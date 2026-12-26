"""Send a command to the running mirror over its local socket (see CommandServer.py).

From a shell (run as the same user as the mirror):
    python3 mirrorctl.py hideModules
    python3 mirrorctl.py toggleModules
    python3 mirrorctl.py setModuleVisible module=Clock visible=false
    python3 mirrorctl.py status

From Python (standard library only, so other projects can copy this file):
    from mirrorctl import sendMirrorCommand
    sendMirrorCommand("hideModules")
    sendMirrorCommand("setModuleVisible", module="Clock", visible=False)
"""

import json
import os
import socket
import sys
from pathlib import Path

socketName = "pisidemirror.sock"  # must match CommandServer.py


def getSocketPath() -> Path:
    runtimeDir = os.environ.get("XDG_RUNTIME_DIR") or "/run/user/{}".format(os.getuid())
    return Path(runtimeDir) / socketName


def sendMirrorCommand(cmd_name: str, timeout_seconds: float = 2.0, **fields) -> dict:
    """Send one command and return the mirror's reply, e.g. {"ok": True, "hidden": True, ...}.

    Raises OSError if the mirror isn't running (or runs as another user).
    """
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(timeout_seconds)
        client.connect(str(getSocketPath()))
        client.sendall((json.dumps({"cmd": cmd_name, **fields}) + "\n").encode())
        reply = b""
        while not reply.endswith(b"\n"):
            chunk = client.recv(4096)
            if not chunk:
                break
            reply += chunk
    return json.loads(reply)


def parse_value(raw_value: str):
    """'false' -> False, '3' -> 3, anything that isn't JSON stays a string."""
    try:
        return json.loads(raw_value)
    except ValueError:
        return raw_value


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        sys.exit(__doc__)
    fields = {}
    for argument in sys.argv[2:]:
        key, separator, value = argument.partition("=")
        if not separator:
            sys.exit("Expected key=value, got {!r}".format(argument))
        fields[key] = parse_value(value)
    try:
        response = sendMirrorCommand(sys.argv[1], **fields)
    except OSError as error:
        sys.exit("Can't reach the mirror at {} ({}). Is it running as this user?".format(getSocketPath(), error))
    print(json.dumps(response, indent=2))
    sys.exit(0 if response.get("ok") else 1)
