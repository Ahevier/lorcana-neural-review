#!/usr/bin/env python3
"""One bounded, offline Air build; invoked by the immutable-job supervisor.

Uses the actual portable compiler versions, never the directory name as a
version claim. Child processes stay in the supervisor's owned process group.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

LAB = Path("/Users/alexhevier/Downloads/brain/lorcana-lab")
WORKTREE = LAB / "worktrees/air-learning-chain-20261127"
TOOLCHAIN = LAB / "tools/rust-1.83.0"
PACKAGE = "lorcana-planner"
MAX_SECONDS = 1740


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for data in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(data)
    return h.hexdigest()


def save(path, value):
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w") as stream:
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    deadline = started + MAX_SECONDS
    cargo, rustc = TOOLCHAIN / "bin/cargo", TOOLCHAIN / "bin/rustc"
    env = os.environ.copy()
    env.update(CARGO_HOME=str(LAB / "tools/cargo-home"), RUSTC=str(rustc),
               CARGO_NET_OFFLINE="true", CARGO_BUILD_JOBS="4",
               CARDNET_RESIDUAL="on", CARGO_TERM_COLOR="never")
    state = {"format": "lorcana-air-chain-build/1", "started_epoch": time.time(),
             "service_id": env.get("AIR_LAB_SERVICE_ID"), "job_id": env.get("AIR_LAB_JOB_ID"),
             "max_seconds": MAX_SECONDS, "worktree": str(WORKTREE),
             "package": PACKAGE, "target": "chain_trace", "deck_mutations": False,
             "deck_search": False, "promotion": False, "automatic_long_run": False,
             "cargo_home": env["CARGO_HOME"], "rustc": str(rustc),
             "toolchain_directory_is_not_a_version_claim": True, "commands": []}
    save(out / "build.json", state)

    def command(argv, label, version=False):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Total build deadline exhausted")
        row = {"label": label, "argv": [str(v) for v in argv], "started_epoch": time.time()}
        state["commands"].append(row)
        save(out / "build.json", state)
        print(json.dumps({"event": "command_started", **row}), flush=True)
        log = out / (label + ".log")
        with log.open("wb") as stream:
            proc = subprocess.run(row["argv"], cwd=WORKTREE, env=env, stdin=subprocess.DEVNULL,
                                  stdout=stream, stderr=subprocess.STDOUT,
                                  timeout=min(remaining, 15) if version else remaining,
                                  check=False)
        row.update(returncode=proc.returncode, finished_epoch=time.time(), log=str(log))
        if version:
            row["actual_version"] = log.read_text().strip()
        save(out / "build.json", state)
        print(json.dumps({"event": "command_finished", **row}), flush=True)
        if proc.returncode != 0:
            raise RuntimeError(label + " exited " + str(proc.returncode) + "; inspect " + str(log))

    try:
        if not cargo.is_file() or not rustc.is_file():
            raise RuntimeError("Portable compiler missing")
        # Verify the specific package locally from its source manifest, offline.
        import tomllib
        manifest = WORKTREE / "crates/planner/Cargo.toml"
        if tomllib.loads(manifest.read_text())["package"]["name"] != PACKAGE:
            raise RuntimeError("Unexpected planner package")
        state["executables"] = {str(path): sha(path) for path in (cargo, rustc)}
        source_files = {WORKTREE / "Cargo.toml", WORKTREE / "Cargo.lock", WORKTREE / ".cargo/config.toml"}
        for folder in ("crates", "data"):
            source_files.update(path for path in (WORKTREE / folder).rglob("*") if path.is_file())
        state["source_manifest"] = {str(path): sha(path) for path in sorted(source_files)}
        save(out / "build.json", state)
        command([cargo, "--version"], "cargo-version", version=True)
        command([rustc, "--version", "--verbose"], "rustc-version", version=True)
        common = ["--release", "-p", PACKAGE, "--bin", "chain_trace", "-j4", "--offline", "--locked"]
        command([cargo, "test", *common], "cargo-test")
        command([cargo, "build", *common], "cargo-build")
        binary = WORKTREE / "target/release/chain_trace"
        if not binary.is_file():
            raise RuntimeError("Build succeeded without expected chain_trace binary")
        # Do not rename/copy into a live service or run it as part of this job.
        state.update(outcome="complete", binary=str(binary), binary_sha256=sha(binary),
                     binary_bytes=binary.stat().st_size)
    except Exception as exc:
        state.update(outcome="failed", error=type(exc).__name__ + ": " + str(exc))
    state.update(finished_epoch=time.time(), elapsed_seconds=time.monotonic() - started)
    save(out / "build.json", state)
    print(json.dumps({"event": "build_finished", "outcome": state["outcome"],
                      "elapsed_seconds": state["elapsed_seconds"], "error": state.get("error")}), flush=True)
    return 0 if state["outcome"] == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
