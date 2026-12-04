"""Fresh-process offline lifecycle probe. No operational workload entry point."""

import os
import subprocess
import sys
import time
from pathlib import Path

from nfl_quant.diagnostics.remediation_profiling.artifacts import checksum, read_json, write_json
from nfl_quant.diagnostics.remediation_profiling.lifecycle import SingleFlight, await_start
from nfl_quant.diagnostics.remediation_profiling.resources import WindowsProcess


def main():
    path, mode = Path(sys.argv[1]), sys.argv[2]
    output, job = path.parent, read_json(path)
    if mode == "lock":
        lease = SingleFlight(job["settings_root"], job["token"])
        try:
            write_json(output / "_lock_ready.json", dict(pid=os.getpid()))
            while not (output / "_cancel").exists():
                time.sleep(0.01)
        finally:
            lease.close(verified_cleanup=True)
        return
    if mode in {"orphan", "orphan-no-handshake"}:
        subprocess.Popen(
            [sys.executable, __file__, str(path), "hold" if mode == "orphan" else "missing"],
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if mode == "orphan-no-handshake":
            return
        deadline = time.perf_counter() + 5
        while not (output / "_passed_start.json").exists() and time.perf_counter() < deadline:
            time.sleep(0.01)
        return
    if mode == "missing":
        time.sleep(30)
        return
    if mode == "delayed":
        time.sleep(0.15)
    await_start(job, output, checksum(path))
    from nfl_quant.diagnostics.remediation_profiling.safety import no_database

    with no_database():
        write_json(output / "_passed_start.json", dict(pid=os.getpid()))
        if mode == "hold":
            time.sleep(30)
        process = WindowsProcess()
        try:
            native = process.sample()
        finally:
            process.close()
        # Probe proves lifecycle only; never claims accepted discovery completion.
        write_json(
            output / "worker_result.json",
            dict(
                measurement_completed=False,
                error=None,
                input_custody_status="UNVERIFIED",
                semantic_comparison_status="NOT_AVAILABLE",
                last_worker_native_counters=native,
            ),
        )


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        write_json(Path(sys.argv[1]).parent / "_probe_failed.json", dict(failed=True))
        raise SystemExit(1) from None
