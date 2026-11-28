"""Read-only, cached process evidence. File activity never implies a live job."""
from datetime import datetime, timezone
from pathlib import Path
import re
import shlex
import subprocess
import threading
import time

MODULES = {"planner.az_loop", "planner.rust_learning", "planner.rust_discovery",
           "planner.meta_league", "planner.rust_roundrobin", "planner.az_train"}
BINARIES = {"az_selfplay", "az_eval", "az_train", "eval_games", "rust_selfplay", "selfplay",
            "learning_selfplay", "learning_eval", "deck_eval", "roundrobin",
            "cardnet_loop", "cardnet_train", "cardnet_reencode", "cardnet_practice", "scenario_suite"}
OUTPUT_FLAGS = {"--run", "--out", "--tasks", "--protocol", "--output", "--exp"}
_lock = threading.Lock()
_cached = None
_cached_at = 0.0
_refresh_done_at = 0.0
_refresh_pending = False
_refresh_thread = None
CACHE_SECONDS = 5.0
FRESH_SECONDS = 15.0
MAX_CWD_PROCESSES = 32


def _resolve_process_cwds(rows):
    """Resolve relative output flags using OS-reported process cwd, never ours.

    This runs only in the background collector. One bounded lsof call covers
    recognised experiment processes; a failed lookup leaves evidence unknown.
    """
    relative = [r for r in rows if any(not Path(p).is_absolute() for p in r['paths'])]
    pids = sorted({r['pid'] for r in relative})[:MAX_CWD_PROCESSES]
    if not pids:
        return rows
    cwds = {}
    try:
        result = subprocess.run(['/usr/sbin/lsof', '-a', '-p', ','.join(map(str, pids)),
                                 '-d', 'cwd', '-Fn'], capture_output=True, text=True,
                                timeout=2, check=False)
        # A process can exit during collection, making lsof return 1 while
        # still supplying valid cwd records for the other requested processes.
        if result.returncode in (0, 1):
            current = None
            for line in result.stdout[:256 * 1024].splitlines():
                if re.fullmatch(r'p\d+', line):
                    current = int(line[1:]) if int(line[1:]) in pids else None
                elif current is not None and line.startswith('n/'):
                    cwds[current] = Path(line[1:])
    except (OSError, subprocess.SubprocessError):
        pass
    for row in relative:
        cwd = cwds.get(row['pid'])
        if cwd is not None:
            try:
                row['paths'] = [str((cwd / p).resolve()) if not Path(p).is_absolute() else p
                                for p in row['paths']]
                row['cwd_verified'] = True
            except (OSError, RuntimeError):
                row['relative_paths_unresolved'] = True
        else:
            row['relative_paths_unresolved'] = True
    return rows


def parse_processes(raw):
    """Keep only recognized experiment programs and their output/task paths."""
    rows = []
    for line in raw.splitlines():
        parts = line.split(None, 3)
        if len(parts) != 4:
            continue
        try:
            pid, cpu = int(parts[0]), float(parts[1])
            argv = shlex.split(parts[3])
        except (ValueError, TypeError):
            continue
        if not argv:
            continue
        binary = Path(argv[0]).name.lower()
        module = argv[argv.index("-m") + 1] if "-m" in argv[:-1] else None
        python = binary.startswith("python") and module in MODULES
        # Recognize an explicitly executed overnight coordinator, never a shell
        # command that merely mentions a run or watches its files.
        script = Path(argv[1]) if len(argv) > 1 else None
        night_shell = (binary in {"zsh", "bash", "sh"} and script is not None
                       and script.is_absolute() and script.name in {"night.sh", "seg3.sh"}
                       and re.fullmatch(r"night-\d{8}", script.parent.name))
        discovery_script = (binary.startswith("python") and script is not None
                            and script.is_absolute() and script.name == "discovery.py"
                            and script.parent.name == "code"
                            and script.parent.parent.name in {"deck-transfer-20261126", "air-deck-discovery-20261127"})
        if not python and binary not in BINARIES and not night_shell and not discovery_script:
            continue
        paths = ([str(script.parent.parent)] if discovery_script else
                 [str(script.parent)] if night_shell else
                 [argv[i + 1] for i, arg in enumerate(argv[:-1]) if arg in OUTPUT_FLAGS])
        if not paths:
            continue
        phase = ("self_play" if binary == "az_selfplay" else
                 "evaluation" if binary in {"az_eval", "eval_games", "learning_eval", "deck_eval", "roundrobin", "scenario_suite"} else
                 "training" if binary in {"az_train", "cardnet_train"} or module == "planner.az_train" else
                 "practice" if binary == "cardnet_practice" else
                 "conversion" if binary == "cardnet_reencode" else "coordinator")
        workers = None
        if "--workers" in argv[:-1]:
            try:
                workers = int(argv[argv.index("--workers") + 1])
            except ValueError:
                pass
        rows.append({"pid": pid, "cpu_percent": cpu, "phase": phase,
                     "workers": workers, "paths": paths})
    return rows


def _collect_processes():
    """Potentially slow OS call. Called by the one daemon, never an HTTP thread.

    subprocess's timeout does not bound process creation on every platform.
    Keeping this off the request path also covers that case.
    """
    result = subprocess.run(["/bin/ps", "-axo", "pid=,pcpu=,etime=,command="],
                            capture_output=True, text=True, timeout=3, check=True)
    return _resolve_process_cwds(parse_processes(result.stdout))


def _refresh_cache():
    global _cached, _cached_at, _refresh_done_at, _refresh_pending
    # Observation age starts before collection. A delayed result must not gain
    # a fresh timestamp merely because the collector finally returned.
    started = time.monotonic()
    observed_at = datetime.now(timezone.utc).isoformat()
    try:
        result = {"available": True, "verified_at": observed_at,
                  "processes": _collect_processes()}
    except Exception:
        result = {"available": False, "verified_at": None, "processes": []}
    finally:
        finished = time.monotonic()
        with _lock:
            _cached = locals().get("result", {"available": False, "verified_at": None, "processes": []})
            _cached_at = started
            _refresh_done_at = finished
            _refresh_pending = False


def process_snapshot():
    """Return current evidence immediately and arrange one background refresh.

    A single pending worker bounds resource use even if OS process creation
    hangs. Stale/missing evidence is unknown, never a negative liveness result.
    """
    global _refresh_pending, _refresh_thread
    now = time.monotonic()
    worker = None
    with _lock:
        if not _refresh_pending and (_cached is None or now - _refresh_done_at >= CACHE_SECONDS):
            _refresh_pending = True
            worker = threading.Thread(target=_refresh_cache, name="lorcana-observer-processes", daemon=True)
            _refresh_thread = worker
        cached, observed, pending = _cached, _cached_at, _refresh_pending
    if worker is not None:
        try:
            worker.start()
        except RuntimeError:
            with _lock:
                _refresh_pending = False
            pending = False
    age = max(0.0, now - observed) if cached is not None else None
    if cached is not None and cached.get("available") and age <= FRESH_SECONDS:
        return {**cached, "age_seconds": age, "refresh_pending": pending}
    return {"available": False, "verified_at": None, "processes": [],
            "last_observed_at": cached.get("verified_at") if cached else None,
            "age_seconds": age, "refresh_pending": pending}


def activity_for(folder, snapshot=None):
    snapshot = process_snapshot() if snapshot is None else snapshot
    status = {"state": "unknown", "verified_at": snapshot["verified_at"],
              "method": "local_process_snapshot"}
    if not snapshot["available"]:
        return status
    folder = Path(folder).resolve()
    def belongs(value):
        path = Path(value)
        # Relative outputs cannot prove which working directory a process uses.
        try:
            return path.is_absolute() and path.resolve().is_relative_to(folder)
        except (OSError, RuntimeError):
            return False
    rows = [r for r in snapshot["processes"] if any(belongs(p) for p in r["paths"])]
    unresolved = any(r.get('relative_paths_unresolved') for r in snapshot['processes'])
    status.update(state="running" if rows else "unknown" if unresolved else "not_running", process_count=len(rows))
    if rows:
        phases = {r["phase"] for r in rows}
        status["phase"] = next((p for p in ("evaluation", "training", "self_play", "practice", "conversion") if p in phases), "coordinator")
        status["cpu_percent"] = round(sum(r["cpu_percent"] for r in rows), 1)
        workers = [r["workers"] for r in rows if r["workers"] is not None]
        if workers:
            status["workers"] = max(workers)
    return status
