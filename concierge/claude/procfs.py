"""Reading /proc: every process this user can see, its RSS, CPU and cwd.

Best-effort throughout. /proc is a race by construction, so a process that
exits mid-read comes back as None, never as an exception.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

PAGE_SIZE = os.sysconf("SC_PAGE_SIZE")
CLOCK_TICKS = os.sysconf("SC_CLK_TCK")

# /proc/<pid>/stat fields, 1-based as in proc(5), measured after comm.
PPID_FIELD = 4
UTIME_FIELD = 14
STIME_FIELD = 15
STARTTIME_FIELD = 22

# Where a live session keeps its scratch directory. The path carries the
# session's own uuid, which is otherwise nowhere in the process table, and that
# uuid is the key to its transcript — so this fd is how a bare `claude` in a
# terminal gets a name instead of a pid.
SCRATCH_ROOT = Path(f"/tmp/claude-{os.getuid()}")
SCRATCH_FD = re.compile(rf"^{re.escape(str(SCRATCH_ROOT))}/([^/]+)/([0-9a-f-]{{36}})/")


@dataclass
class Proc:
    pid: int
    ppid: int
    argv: tuple[str, ...]
    rss_kb: int
    ticks: int
    starttime: int
    cwd: str | None = None

    @property
    def cmdline(self) -> str:
        return " ".join(self.argv)


def _stat_fields(pid: int) -> list[str] | None:
    """Everything after comm in /proc/<pid>/stat.

    Split after the LAST ')': comm is parenthesised and may itself contain
    spaces and brackets, so naive whitespace splitting misreads every field
    after it. Same trick, same reason, as reaper._proc_field.
    """
    try:
        return Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()
    except OSError:
        return None


def _field(fields: list[str], index: int) -> int:
    offset = index - 3  # fields[0] is field 3 (state)
    try:
        return int(fields[offset])
    except (IndexError, ValueError):
        return 0


def read_proc(pid: int) -> Proc | None:
    """One process, or None if it went away while we were reading it.

    Everything here is best-effort by design: /proc is a race by construction
    and a scan that raises on a process exiting mid-sweep would fail exactly
    when the machine is busiest.
    """
    fields = _stat_fields(pid)
    if fields is None:
        return None
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return None
    argv = tuple(part for part in raw.decode("utf-8", "replace").split("\0") if part)
    if not argv:
        return None  # a kernel thread
    try:
        # statm field 2 is resident pages — one small read rather than parsing
        # the 50-line /proc/<pid>/status for the same number.
        resident = int(Path(f"/proc/{pid}/statm").read_text().split()[1])
    except (OSError, IndexError, ValueError):
        resident = 0
    return Proc(
        pid=pid,
        ppid=_field(fields, PPID_FIELD),
        argv=argv,
        rss_kb=resident * PAGE_SIZE // 1024,
        ticks=_field(fields, UTIME_FIELD) + _field(fields, STIME_FIELD),
        starttime=_field(fields, STARTTIME_FIELD),
        cwd=_readlink(f"/proc/{pid}/cwd"),
    )


def _readlink(path: str) -> str | None:
    try:
        return os.readlink(path)
    except OSError:
        return None


def scan() -> dict[int, Proc]:
    """Every process this user can see, by pid."""
    procs: dict[int, Proc] = {}
    for entry in os.scandir("/proc"):
        if not entry.name.isdigit():
            continue
        proc = read_proc(int(entry.name))
        if proc is not None:
            procs[proc.pid] = proc
    return procs


def boot_time() -> float:
    """Epoch seconds at boot, for turning a starttime into an age."""
    for line in Path("/proc/stat").read_text().splitlines():
        if line.startswith("btime "):
            return float(line.split()[1])
    return 0.0


def session_uuid(pid: int) -> tuple[str, str] | None:
    """(project slug, session uuid) from the scratch directory the session holds
    open, or None.

    Present for every ordinary `claude` session — the concierge's own, jobs,
    and anything started in a terminal — and absent for `claude.exe --print`
    sessions driven over Remote Control, which take a different code path.
    Absence therefore means "no name available", never "not a session".
    """
    try:
        entries = os.listdir(f"/proc/{pid}/fd")
    except OSError:
        return None
    for name in entries:
        target = _readlink(f"/proc/{pid}/fd/{name}")
        if not target:
            continue
        match = SCRATCH_FD.match(target + "/")
        if match:
            return match.group(1), match.group(2)
    return None
