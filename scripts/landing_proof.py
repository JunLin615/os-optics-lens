"""Print the run that already passed a CI job on the tree a merge put on `main`, or nothing.

    python3 scripts/landing_proof.py WORKFLOW_FILE JOB_NAME

A job that depends only on the committed tree need not repeat after the merge when all of this holds:

- the landed commit (HEAD) has the same tree as the pull request's head commit;
- the parent of HEAD, which was on `main`, is an ancestor of that head commit. Every earlier state of `main` then is
  too, so merging the head into `main` for the pull request's test gave the tree of the head itself;
- GitHub lists a completed, successful `pull_request` run of the same workflow file for that head commit, other than
  this run, in which the job named JOB_NAME succeeded. A job that was skipped does not count.

The run may come from a fork, whose pull request can edit the workflow and the tests. That does not weaken the
proof: the tree is the one that landed, so a repeat would run the same edited files. Nothing is downloaded from the
run. Do not use this for a job that reads anything outside the tree that can change a result, such as the current
os-optics commit.

Every doubt, including a Git or API error, prints nothing, and the job runs. The reason goes to standard error.
Reads PR_HEAD_SHA, GITHUB_REPOSITORY, GITHUB_RUN_ID and, through `gh`, GH_TOKEN with `actions: read`.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Any


class Unproven(Exception):
    """Why the job has to run."""


def git(*args: str) -> str:
    done = subprocess.run(["git", *args], capture_output=True, text=True)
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


def same_tree(head: str) -> None:
    """Raise Unproven unless HEAD is `head` merged into a `main` that `head` already contained."""
    if subprocess.run(["git", "cat-file", "-e", f"{head}^{{commit}}"], capture_output=True).returncode != 0:
        git("fetch", "--quiet", "--no-tags", "origin", head)  # a squash or rebase merge leaves the head off main
    if git("rev-parse", "HEAD^{tree}") != git("rev-parse", f"{head}^{{tree}}"):
        raise Unproven("the landed tree differs from the pull request head")
    if subprocess.run(["git", "merge-base", "--is-ancestor", "HEAD^1", head], capture_output=True).returncode != 0:
        raise Unproven("main had moved past the pull request head")


def passed_run(repository: str, workflow: str, job: str, head: str, this_run: str) -> str:
    """The ID of another successful pull request run of `workflow` on `head` in which `job` succeeded."""
    runs = api(f"repos/{repository}/actions/workflows/{workflow}/runs"
               f"?head_sha={head}&event=pull_request&status=success&per_page=20")
    for run in runs["workflow_runs"]:
        if (str(run["id"]) == this_run or run["head_sha"] != head or run["event"] != "pull_request"
                or run["status"] != "completed" or run["conclusion"] != "success"):
            continue
        jobs = api(f"repos/{repository}/actions/runs/{run['id']}/jobs?per_page=100")["jobs"]
        if any(item["name"] == job and item["conclusion"] == "success" for item in jobs):
            return str(run["id"])
    raise Unproven(f"no successful pull request run of {workflow} passed {job!r} on {head}")


def main() -> int:
    workflow, job = sys.argv[1:]
    try:
        head, this_run = os.environ["PR_HEAD_SHA"], os.environ["GITHUB_RUN_ID"]
        same_tree(head)
        print(passed_run(os.environ["GITHUB_REPOSITORY"], workflow, job, head, this_run))
    except (Unproven, KeyError, TypeError, OSError) as reason:
        print(f"{job} runs again: {reason}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
