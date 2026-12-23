"""Print the run that already passed a CI job on the tree a merge put on `main`, or nothing.

    python3 scripts/landing_proof.py WORKFLOW_FILE JOB_NAME --python VERSION
    python3 scripts/landing_proof.py --record

A job that depends only on the committed tree and the Python interpreter need not repeat after the merge when
GitHub lists a completed, successful `pull_request` run of the same workflow file for the pull request's head commit,
other than this run, in which the job named JOB_NAME succeeded and recorded, as its only `Lens tested tree`
annotation, exactly the tree of the landed commit (HEAD) and Python VERSION. The job records them itself right after
its checkout, with the line that `--record` prints, so the proof compares what was tested with what landed. It holds
for a merge, squash or rebase landing alike, whatever `main` did between that run and the merge. A job that was
skipped, a run from before the job recorded its tree, and a run on another tree or Python do not count.

The run may come from a fork, whose pull request can edit the workflow and the tests. That does not weaken the
proof: the tree is the one that landed, so a repeat would run the same edited files. Nothing is downloaded from the
run. Do not use this for a job that reads anything else that can change a result, such as the current os-optics
commit or a build tool resolved from a package index.

Every doubt, including a Git or API error, prints nothing, and the job runs. The reason goes to standard error.
Reads PR_HEAD_SHA, GITHUB_REPOSITORY, GITHUB_RUN_ID and, through `gh`, GH_TOKEN with `actions: read` and
`checks: read`.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import subprocess
import sys
from typing import Any

TITLE = "Lens tested tree"
"""The title of the annotation in which a job records what it tested."""
COMMIT = re.compile(r"^[0-9a-f]{40}$")


class Unproven(Exception):
    """Why the job has to run."""


def git(*args: str) -> str:
    done = subprocess.run(["git", *args], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if done.returncode != 0:
        raise Unproven(f"git {args[0]} failed: {done.stderr.strip() or done.returncode}")
    return done.stdout.strip()


def api(path: str) -> Any:
    done = subprocess.run(["gh", "api", path], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if done.returncode != 0:
        raise Unproven(f"GitHub API request failed: {done.stderr.strip() or done.returncode}")
    try:
        return json.loads(done.stdout)
    except ValueError:
        raise Unproven("GitHub API returned no JSON") from None


def evidence(tree: str, python: str) -> str:
    """The annotation message that records a test of `tree` with Python `python`."""
    return f"tree={tree} python={python}"


def record_line() -> str:
    """The workflow command with which a job records the tree it checked out and the Python it runs."""
    return f"::notice title={TITLE}::{evidence(git('rev-parse', 'HEAD^{tree}'), platform.python_version())}"


def recorded(repository: str, job: dict) -> list:
    """The messages of the job's `Lens tested tree` annotations."""
    annotations = api(f"repos/{repository}/check-runs/{job['id']}/annotations?per_page=100")
    return [item.get("message") for item in annotations if item.get("title") == TITLE]


def passed_run(repository: str, workflow: str, job: str, head: str, this_run: str, expected: str) -> str:
    """The ID of another successful pull request run of `workflow` on `head` whose `job` passed on `expected`."""
    runs = api(f"repos/{repository}/actions/workflows/{workflow}/runs"
               f"?head_sha={head}&event=pull_request&status=success&per_page=20")
    seen = []
    for run in runs["workflow_runs"]:
        if (str(run["id"]) == this_run or run["head_sha"] != head or run["event"] != "pull_request"
                or run["status"] != "completed" or run["conclusion"] != "success"):
            continue
        for item in api(f"repos/{repository}/actions/runs/{run['id']}/jobs?per_page=100")["jobs"]:
            if item["name"] != job or item["conclusion"] != "success":
                continue
            messages = recorded(repository, item)
            if messages == [expected]:
                return str(run["id"])
            seen.append(f"run {run['id']} recorded {messages or 'nothing'}")
    raise Unproven(f"no successful pull request run of {workflow} passed {job!r} on {head} with {expected}"
                   + (f" ({'; '.join(seen)})" if seen else ""))


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("workflow", nargs="?")
    parser.add_argument("job", nargs="?")
    parser.add_argument("--python", metavar="VERSION", help="the Python version the job would run with now")
    parser.add_argument("--record", action="store_true", help="print the line that records this checkout")
    args = parser.parse_args()
    if args.record:
        try:
            print(record_line())
        except Unproven as reason:
            print(reason, file=sys.stderr)
            return 1
        return 0
    if not (args.workflow and args.job and args.python):
        parser.error("WORKFLOW_FILE, JOB_NAME and --python are required")
    try:
        head, this_run = os.environ["PR_HEAD_SHA"], os.environ["GITHUB_RUN_ID"]
        if not COMMIT.match(head):
            raise Unproven(f"no pull request head commit ({head!r})")
        expected = evidence(git("rev-parse", "HEAD^{tree}"), args.python)
        print(passed_run(os.environ["GITHUB_REPOSITORY"], args.workflow, args.job, head, this_run, expected))
    except (Unproven, KeyError, TypeError, AttributeError, OSError) as reason:
        print(f"{args.job} runs again: {reason}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
