"""One background CLI process at a time (lint or bench run) for the GUI."""
from __future__ import annotations

import re
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

PROGRESS = re.compile(r"^\[(\d+)/(\d+)\]")


class JobBusy(Exception):
    pass


class Jobs:
    def __init__(self, root: Path):
        self.root = root
        self._lock = threading.RLock()
        self._job: dict[str, Any] | None = None
        self._proc: subprocess.Popen | None = None
        self._next = 1

    def _run_dirs(self) -> set[str]:
        runs = self.root / "runs"
        return {p.name for p in runs.iterdir() if p.is_dir()} if runs.is_dir() else set()

    def start(self, kind: str, args: list[str]) -> dict[str, Any]:
        with self._lock:
            if self._job and self._job["state"] == "running":
                raise JobBusy("a run is already in progress")
            before = self._run_dirs()
            cmd = [sys.executable, "-m", "aaslint", *args]
            self._proc = subprocess.Popen(cmd, cwd=self.root, stdout=subprocess.DEVNULL,
                                          stderr=subprocess.PIPE, text=True, bufsize=1)
            self._job = {
                "id": self._next, "kind": kind, "args": args, "state": "running",
                "started": time.time(), "ended": None, "exit_code": None,
                "progress": None, "log": deque(maxlen=500), "run_id": None,
                "_before": before,
            }
            self._next += 1
            threading.Thread(target=self._watch, args=(self._proc, self._job),
                             daemon=True).start()
            return self.current()

    def _watch(self, proc: subprocess.Popen, job: dict[str, Any]) -> None:
        assert proc.stderr is not None
        for line in proc.stderr:
            line = line.rstrip("\n")
            m = PROGRESS.match(line)
            with self._lock:
                if m:
                    job["progress"] = [int(m.group(1)), int(m.group(2))]
                job["log"].append(line)
        code = proc.wait()
        with self._lock:
            new = sorted(self._run_dirs() - job["_before"])
            job["run_id"] = new[-1] if new else None
            job["exit_code"] = code
            job["ended"] = time.time()
            if job["state"] == "running":
                job["state"] = "done" if code == 0 else "failed"

    def current(self) -> dict[str, Any] | None:
        with self._lock:
            job = self._job
            if job is None:
                return None
            return {k: (list(v) if k == "log" else v) for k, v in job.items()
                    if not k.startswith("_")}

    def cancel(self) -> dict[str, Any] | None:
        with self._lock:
            if self._job and self._job["state"] == "running" and self._proc:
                self._job["state"] = "cancelled"
                self._proc.terminate()
        return self.current()
