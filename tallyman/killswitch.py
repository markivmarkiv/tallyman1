"""Kill switch: one action stops everything, immediately, mid-run.

Four ways to pull it, all ending in the same ``KillSwitch.trip()``:

1. ``tallyman stop`` - writes the STOP file and signals the agent process.
2. The STOP button on the live monitor (POST /api/stop).
3. Dropping a file named ``STOP`` (or an email whose subject is STOP) into the inbox,
   so it can be stopped from a phone through the same channel the statements arrive by.
   Anyone who can deliver to the inbox can stop it; that is deliberate: stopping is always safe.
4. Ctrl-C / SIGTERM.

What "stops" means, enforced in code:

* Every tool call goes through ``Tools.call`` which checks the switch *before*
  the call starts. Pending calls are cancelled, never started.
* Long calls (LLM requests, sandboxed test runs) run in a worker thread or a
  child process group. The main thread waits on the kill event, not on the
  call, so a trip returns control at once. Child process groups are SIGKILLed.
  An LLM response that arrives after the trip is discarded unread.
* Ledger writes happen in one database transaction per statement. A trip before
  COMMIT rolls it back: the ledger is exactly as it was, and the statement stays
  in the inbox to be processed again after ``tallyman resume``.
* The switch is sticky: the STOP file stays until ``tallyman resume``.
"""

from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Optional, TypeVar

T = TypeVar("T")


class Killed(Exception):
    """Raised inside the agent when the kill switch trips."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class KillSwitch:
    def __init__(self, state_dir: Path, remote_check: Optional[Callable[[], Optional[str]]] = None,
                 remote_interval: float = 15.0):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.stop_file = self.state_dir / "STOP"
        self.pid_file = self.state_dir / "agent.pid"
        self._event = threading.Event()
        self._reason = ""
        self._procs: set[subprocess.Popen] = set()
        self._lock = threading.Lock()
        self._remote_check = remote_check
        self._remote_interval = remote_interval
        self._remote_last = 0.0
        self._listeners: list[Callable[[str], None]] = []
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="tallyman-call")

    # ---- control -------------------------------------------------------
    def on_trip(self, fn: Callable[[str], None]) -> None:
        self._listeners.append(fn)

    def trip(self, reason: str, persist: bool = True) -> None:
        if persist:
            try:
                self.stop_file.write_text(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {reason}\n")
            except OSError:
                pass
        first = not self._event.is_set()
        self._reason = self._reason or reason
        self._event.set()
        self._kill_children()
        if first:
            for fn in list(self._listeners):
                try:
                    fn(reason)
                except Exception:
                    pass

    def reset(self) -> None:
        if self.stop_file.exists():
            self.stop_file.unlink()
        self._event.clear()
        self._reason = ""

    def install_signal_handlers(self) -> None:
        self.pid_file.write_text(str(os.getpid()))

        def handler(signum, _frame):
            self.trip(f"signal {signal.Signals(signum).name}")

        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGUSR1):
            signal.signal(sig, handler)

    # ---- checks --------------------------------------------------------
    @property
    def tripped(self) -> bool:
        if self._event.is_set():
            return True
        if self.stop_file.exists():
            self.trip(self.stop_file.read_text().strip() or "STOP file present", persist=False)
            return True
        if self._remote_check and time.time() - self._remote_last > self._remote_interval:
            self._remote_last = time.time()
            try:
                why = self._remote_check()
            except Exception:
                why = None  # remote check failing must not stop the agent, nor block it
            if why:
                self.trip(why)
                return True
        return False

    @property
    def reason(self) -> str:
        return self._reason

    def check(self) -> None:
        if self.tripped:
            raise Killed(self._reason)

    def sleep(self, seconds: float) -> None:
        """Interruptible sleep."""
        end = time.time() + seconds
        while time.time() < end:
            self.check()
            self._event.wait(min(1.0, end - time.time()))
        self.check()

    # ---- cancellable execution ----------------------------------------
    def run_cancellable(self, fn: Callable[..., T], *args: Any, timeout: float = 300, **kwargs: Any) -> T:
        """Run fn in a worker; return its result, or raise Killed the moment the switch trips.

        The worker's result is discarded if the switch trips first."""
        self.check()
        fut: Future = self._pool.submit(fn, *args, **kwargs)
        deadline = time.time() + timeout
        while True:
            if self.tripped:
                fut.cancel()
                raise Killed(self._reason)
            try:
                return fut.result(timeout=0.2)
            except TimeoutError:
                pass
            except Exception as e:  # concurrent.futures.TimeoutError is TimeoutError on 3.11+
                if type(e).__name__ == "TimeoutError":
                    pass
                else:
                    raise
            if time.time() > deadline:
                fut.cancel()
                raise TimeoutError(f"call exceeded {timeout}s")

    def popen(self, *args: Any, **kwargs: Any) -> subprocess.Popen:
        """Start a child in its own process group so a trip can SIGKILL the whole tree."""
        self.check()
        kwargs.setdefault("start_new_session", True)
        p = subprocess.Popen(*args, **kwargs)
        with self._lock:
            self._procs.add(p)
        return p

    def wait_proc(self, p: subprocess.Popen, timeout: float) -> int:
        deadline = time.time() + timeout
        try:
            while True:
                rc = p.poll()
                if rc is not None:
                    return rc
                if self.tripped:
                    self._killpg(p)
                    raise Killed(self._reason)
                if time.time() > deadline:
                    self._killpg(p)
                    raise TimeoutError(f"process exceeded {timeout}s")
                self._event.wait(0.1)
        finally:
            with self._lock:
                self._procs.discard(p)

    def _killpg(self, p: subprocess.Popen) -> None:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

    def _kill_children(self) -> None:
        with self._lock:
            procs = list(self._procs)
        for p in procs:
            self._killpg(p)


def signal_running_agent(state_dir: Path) -> Optional[int]:
    pid_file = Path(state_dir) / "agent.pid"
    if not pid_file.exists():
        return None
    try:
        pid = int(pid_file.read_text().strip())
        os.kill(pid, signal.SIGUSR1)
        return pid
    except (ValueError, ProcessLookupError, PermissionError):
        return None
