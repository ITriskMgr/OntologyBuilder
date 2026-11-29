"""scripts/demo.sh --interactive driven through a pseudo-terminal (simulated owner).

A pty answers each typed-digest prompt and the software stand-in signer replaces the Secure
Enclave helper. Real: the script, every CLI step, enrolment, both signatures and their checks,
the release and consumer verification.
"""
import json
import os
import pty
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def test_interactive_demo_end_to_end(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC", "OPENAI", "OBAI"))}
    env.update(OBAI_OWNER_KEY_HELPER=str(REPO / "tools/testing/soft-owner-key"),
               OBAI_OWNER_KEY_FILE=str(tmp_path / "key.pem"), OBAI_DEMO_DIR=str(tmp_path / "demo-project"))
    pid, fd = pty.fork()
    if pid == 0:
        os.chdir(REPO)
        os.execve("/bin/bash", ["/bin/bash", "scripts/demo.sh", "--interactive"], env)
    import select
    import signal
    import time
    buf, answered, deadline = b"", 0, time.monotonic() + 180
    while True:
        if time.monotonic() > deadline:
            os.kill(pid, signal.SIGKILL)
            raise AssertionError("interactive demo timed out (waiting on an unexpected prompt?):\n" +
                                 buf.decode("utf-8", "replace")[-1500:])
        ready, _, _ = select.select([fd], [], [], 1.0)
        if not ready:
            continue
        try:
            chunk = os.read(fd, 4096)
        except OSError:
            break
        if not chunk:
            break
        buf += chunk
        prompts = re.findall(rb"digest ([0-9a-f]{8})\xe2\x80\xa6 to continue", buf)
        if len(prompts) > answered:
            os.write(fd, prompts[answered] + b"\n")
            answered += 1
    _, status = os.waitpid(pid, 0)
    out = buf.decode("utf-8", "replace")
    assert os.waitstatus_to_exitcode(status) == 0, out[-3000:]
    assert answered == 6  # enrol, ORSD, CQ, design, group, safeguards
    verify = subprocess.run([str(REPO / ".venv/bin/obai"), "--json", "release", "verify",
                             str(tmp_path / "demo-project/releases/0.1.0")], capture_output=True, text=True)
    rep = json.loads(verify.stdout)
    assert rep["ok"] and rep["signatures"]["checked"] == 4 and rep["signatures"]["valid"] == 4
    assert rep["approvals_notice"] is None  # signed approvals, not scripted ones
