"""Regression coverage for #10001: ``make stop`` noise for exited candidates.

``_is_deerflow_pid`` reads ``/proc/<pid>/environ`` to spot daemon children
that lsof misses. When the candidate exited after ``pgrep`` listed it, the
shell printed ``/proc/<pid>/environ: No such process`` during a shutdown
that otherwise succeeded, because ``2>/dev/null`` sat after the input
redirection and only covered ``tr`` itself, not the shell opening the file.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
from support.shell import require_script_bash

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVE_SH = REPO_ROOT / "scripts" / "serve.sh"

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="exercises /proc/<pid>/environ")


def _extract_shell_function(name: str) -> str:
    text = SERVE_SH.read_text(encoding="utf-8")
    marker = f"{name}() {{"
    start = text.index(marker)
    depth = 0
    chunks: list[str] = []

    for line in text[start:].splitlines(keepends=True):
        chunks.append(line)
        depth += line.count("{") - line.count("}")
        if depth == 0:
            return "".join(chunks)

    raise AssertionError(f"Could not extract shell function {name}")


def _is_deerflow_pid(pid: int, repo_root: Path) -> subprocess.CompletedProcess[str]:
    bash = require_script_bash()
    script = f"""
REPO_ROOT={shlex.quote(str(repo_root))}
DEERFLOW_ROOTS={shlex.quote(str(repo_root))}

lsof() {{
    return 1
}}

{_extract_shell_function("_is_deerflow_pid")}

_is_deerflow_pid {pid}
"""
    return subprocess.run([bash, "-c", script], capture_output=True, text=True)


def test_exited_candidate_falls_back_quietly(tmp_path):
    pid = os.fork()
    if pid == 0:
        os._exit(0)
    try:
        # Hold the child as a zombie: /proc/<pid>/environ still looks
        # readable, but opening it fails, which is the #10001 shape.
        os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT)
        result = _is_deerflow_pid(pid, tmp_path)
    finally:
        os.waitpid(pid, 0)

    assert result.returncode == 1
    assert result.stderr == ""


def test_live_tagged_process_is_recognized(tmp_path):
    proc = subprocess.Popen(
        ["sleep", "30"],
        env={**os.environ, "DEERFLOW_DAEMON_ROOT": str(tmp_path)},
    )
    try:
        result = _is_deerflow_pid(proc.pid, tmp_path)
    finally:
        proc.terminate()
        proc.wait()

    assert result.returncode == 0
    assert result.stderr == ""
