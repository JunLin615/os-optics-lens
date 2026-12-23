"""Run test modules side by side, one `python -m unittest` process per module.

    PYTHONPATH=src:tests python scripts/run_test_modules.py test_query_unit test_cli

The retrieval jobs use it so that single-process suites share one checkout and one runner. Every module runs even
when another fails. The output of each module is printed as one block when it finishes. The exit status is 0 only
when every module passed; an empty list is an error. Standard library only.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

SLOWEST_FIRST = (
    "test_retrieval_mirrorless", "test_cli", "test_query_unit", "test_telescope_observation", "test_intake_review",
    "test_build", "test_model_band_coverage", "test_docs_examples",
)
"""Modules that take 20 s or more on the CI runner, slowest first (about 130 s down to 20 s each on its own).

They start before the others so that no long module is left to run alone at the end. The order changes only how
long a run takes.
"""


def ordered(modules: list[str]) -> list[str]:
    """The distinct modules in the order they start."""
    rank = {name: number for number, name in enumerate(SLOWEST_FIRST)}
    return sorted(dict.fromkeys(modules), key=lambda name: rank.get(name, len(rank)))


def run_module(module: str, env: dict[str, str]) -> tuple[int, float, str]:
    started = time.monotonic()
    done = subprocess.run([sys.executable, "-m", "unittest", "-v", module], env=env, text=True, errors="replace",
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return done.returncode, time.monotonic() - started, done.stdout


def run_modules(modules: list[str], jobs: int) -> dict[str, int]:
    """Run each module in its own process, `jobs` at a time, and return the exit status of each."""
    env = dict(os.environ)
    if jobs > 1:
        # Each process gets one CPU, as in scripts/check_intake.py.
        for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
            env.setdefault(name, "1")
    folded = os.environ.get("GITHUB_ACTIONS") == "true"
    statuses = {}
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        running = {pool.submit(run_module, module, env): module for module in ordered(modules)}
        for future in as_completed(running):
            module = running[future]
            status, seconds, output = future.result()
            statuses[module] = status
            title = f"{module}: {'passed' if status == 0 else f'FAILED (exit {status})'} in {seconds:.1f} s"
            fold = folded and status == 0  # a failure stays unfolded in the log
            print(f"::group::{title}" if fold else f"=== {title}")
            print(output, end="" if output.endswith("\n") else "\n")
            print("::endgroup::" if fold else "", flush=True)
    return statuses


def main() -> int:
    parser = argparse.ArgumentParser(description="Run test modules side by side, one process per module.")
    parser.add_argument("modules", nargs="+", metavar="MODULE")
    parser.add_argument("--jobs", type=int, default=0, metavar="N",
                        help="modules to run at the same time; 0 (the default) means one per CPU")
    args = parser.parse_args()
    if args.jobs < 0:
        parser.error("--jobs must be 0 or more")
    statuses = run_modules(args.modules, args.jobs or getattr(os, "process_cpu_count", os.cpu_count)() or 1)
    failed = sorted(module for module, status in statuses.items() if status != 0)
    print(f"{len(statuses) - len(failed)} of {len(statuses)} modules passed.")
    for module in failed:
        print(f"::error::{module} failed" if os.environ.get("GITHUB_ACTIONS") == "true" else f"FAILED: {module}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
