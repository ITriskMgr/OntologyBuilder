"""How ROBOT, WIDOCO and the query helper (offline.py) are run: always with the network denied, never on trust (BACKLOG 61).

An ontology can name web addresses, and WIDOCO tries to open the addresses of imports. Both tools also bundle
libraries with known advisories (docs/security/java-libraries-2026-11-29.md). So every run has:
  * macOS's sandbox with all network access denied. A sandbox cannot be nested in a different one: then the caller's
    sandbox must already deny the network, which is checked without sending anything. If neither holds, the tool
    does not run;
  * Java deserialization refused (neither tool needs it on these paths);
  * a fixed environment (no JAVA_TOOL_OPTIONS or logging settings from the caller) and a temporary folder of its own.
"""
from __future__ import annotations

import errno
import socket
import subprocess
from pathlib import Path

from .util import ObaiError

SANDBOX_EXEC = "/usr/bin/sandbox-exec"
NO_NETWORK = "(version 1)(allow default)(deny network*)"
JVM_FLAGS = ["-Djdk.serialFilter=!*", "-Djava.awt.headless=true", "-Duser.timezone=UTC", "-Dfile.encoding=UTF-8",
             "-XX:-UsePerfData"]
NESTED = (71, "sandbox-exec: sandbox_apply: Operation not permitted")  # sandbox-exec's own refusal: nothing was run


def network_denied() -> bool:
    """True when this process may not use the network. Connecting a UDP socket sends nothing."""
    for family, addr in ((socket.AF_INET, ("192.0.2.1", 9)), (socket.AF_INET6, ("2001:db8::1", 9))):
        try:
            with socket.socket(family, socket.SOCK_DGRAM) as s:
                s.connect(addr)
            return False
        except OSError as e:
            if e.errno != errno.EPERM:  # e.g. simply offline: that is not a guarantee
                return False
    return True


def run_offline(cmd: list[str], cwd: Path, timeout: float, *, sandbox: list[str] | None = None,
                stdin: str | None = None) -> tuple[subprocess.CompletedProcess, str]:
    """Run cmd with the network denied; returns (result, how). Raises ObaiError when that cannot be ensured.
    `sandbox`: other arguments for sandbox-exec, which must also deny the network."""
    if not Path(SANDBOX_EXEC).exists():
        raise ObaiError("missing_dependency", f"{SANDBOX_EXEC} is missing, so the network cannot be denied; not run")
    cwd = Path(cwd).resolve()
    env = {"PATH": "/usr/bin:/bin", "HOME": str(cwd), "TMPDIR": str(cwd)}

    def go(args):
        more = {} if stdin is None else {"input": stdin}
        return subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout, **more)
    r = go([SANDBOX_EXEC, *(sandbox or ["-p", NO_NETWORK]), *cmd])
    # exactly sandbox-exec's own message and nothing else: text from an ontology can never trigger this
    if (r.returncode, r.stderr.strip()) != NESTED or r.stdout:
        return r, "network denied"
    if not network_denied():
        raise ObaiError("policy_denied", "already inside a sandbox that allows the network, so it cannot be denied; "
                                         "not run")
    return go(cmd), "inside the caller's sandbox, which denies the network"


def offline_problem() -> str | None:
    """Why ROBOT and WIDOCO cannot be run with the network denied, or None."""
    try:
        r, _how = run_offline(["/usr/bin/true"], Path("/"), 20)
    except ObaiError as e:
        return e.message
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"the network cannot be denied ({type(e).__name__}); not run"
    return None if r.returncode == 0 else "the network cannot be denied (sandbox-exec failed); not run"


def run_java(java: str, args: list[str], cwd: Path, timeout: float) -> tuple[subprocess.CompletedProcess, str]:
    return run_offline([java, *JVM_FLAGS, f"-Djava.io.tmpdir={Path(cwd).resolve()}", *args], cwd, timeout)
