"""The push gate: decides whether one exact commit may leave this container.

Git runs it before every push and refuses the push unless it exits with 0, so a
crash or a timeout stops the push as well. The hook takes this file and the
checker's instructions from main, so that a change to them can't approve itself.

    python tools/push_gate.py                  read the pushed refs from Git
    python tools/push_gate.py --reset BRANCH   forget the rejections of BRANCH
"""

import json
import os
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

MAIN = "refs/heads/main"
BASE = "origin/main"
TIMEOUT = 180
UV_RUN = ("uv", "run", "--locked")
MAX_REJECTIONS = 3

INSTRUCTIONS = Path(__file__).with_name("checker.md")
# One directory for each commit that waits for the checker or has its verdict. It isn't
# inside .git, because Claude Code protects that from its agents.
REVIEWS = Path(tempfile.gettempdir()) / "citadel-push-gate"

# Set by Git for its hooks. They would point every other Git command at the wrong place.
GIT_HOOK_VARIABLES = (
    "GIT_DIR",
    "GIT_INDEX_FILE",
    "GIT_PREFIX",
    "GIT_WORK_TREE",
    "VIRTUAL_ENV",
)


class PushRefusedError(Exception):
    """The push must not happen; the message says why and what to do."""


def run(
    *command: str, cwd: Path | None = None, stdin: str = ""
) -> subprocess.CompletedProcess[str]:
    """Run a command and, at the timeout, kill it together with everything it started."""
    with subprocess.Popen(
        command,
        cwd=cwd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    ) as process:
        try:
            # Bytes that aren't UTF-8 have to come out as they went in, and so do line
            # ends, which Python's own text mode would change.
            output, _ = process.communicate(
                stdin.encode("utf-8", "surrogateescape"), TIMEOUT
            )
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            message = f"{' '.join(command[:4])} took longer than {TIMEOUT} seconds"
            raise PushRefusedError(message) from None
    text = output.decode("utf-8", "surrogateescape")
    return subprocess.CompletedProcess(command, process.returncode, text)


def git(*arguments: str) -> str:
    result = run("git", *arguments)
    if result.returncode != 0:
        message = f"git {arguments[0]} failed:\n{result.stdout}"
        raise PushRefusedError(message)
    return result.stdout.strip()


@contextmanager
def checked_out(commit: str) -> Generator[Path]:
    """Check the commit out on its own, so that uncommitted files can't influence a check."""
    with tempfile.TemporaryDirectory(prefix="push-gate-") as directory:
        tree = Path(directory) / "tree"
        git("worktree", "add", "--quiet", "--detach", str(tree), commit)
        try:
            yield tree
        finally:
            git("worktree", "remove", "--force", str(tree))


def run_check(name: str, tree: Path, *command: str) -> None:
    result = run(*UV_RUN, *command, cwd=tree)
    if result.returncode != 0:
        message = f"{name} failed:\n{result.stdout}"
        raise PushRefusedError(message)
    print(f"push gate: {name} passed", file=sys.stderr)


def scan_for_secrets(commit: str, tree: Path) -> None:
    """Scan every commit of the push, because a secret removed again stays in the history.

    Betterleaks reads the history as plain text. Its own mode for diffs skips files by
    their name, for example images and lock files.
    """
    history = git(
        "log",
        "--patch",
        "--unified=0",
        # Include files that Git takes for binary, and what each merge itself changed.
        "--text",
        "--diff-merges=separate",
        f"{BASE}..{commit}",
        # Without the zero bytes, the scanner can read UTF-16.
    ).replace("\0", "")
    result = run(
        *(*UV_RUN, "betterleaks", "stdin", "--no-allow-signatures", "--redact"),
        *("--log-level", "error", "--silent", "--output", "-", "--jsonl"),
        cwd=tree,
        stdin=history,
    )
    if result.returncode != 0:
        findings = "\n".join(describe_findings(result.stdout, history.split("\n")))
        message = (
            f"the secret scan found something:\n{findings or result.stdout}\n"
            "Stop here and ask the user. Don't push, and don't silence the finding yourself."
        )
        raise PushRefusedError(message)
    print("push gate: secret scan passed", file=sys.stderr)


def describe_findings(report: str, history: list[str]) -> Generator[str]:
    for line in report.splitlines():
        if not line.startswith("{"):
            continue
        if finding := json.loads(line).get("finding"):
            place = locate(finding["location"]["start_line"], history)
            yield f"- {finding['rule_id']} in {place}"


def locate(line: int, history: list[str]) -> str:
    """Name the commit and file that a line of ``git log --patch`` belongs to."""
    file = "its message"
    for text in reversed(history[:line]):
        if text.startswith("+++ ") and file == "its message":
            file = text.removeprefix("+++ ").removeprefix("b/")
        if text.startswith("commit "):
            return f"commit {text.split()[1][:12]}, {file}"
    return f"line {line} of the history"


def prepare_review(commit: str, branch: str) -> None:
    """Lay out everything the checker needs. It has no shell, and none of our history."""
    REVIEWS.mkdir(exist_ok=True)
    final = REVIEWS / commit
    with tempfile.TemporaryDirectory(dir=REVIEWS, prefix="new-") as directory:
        review = Path(directory) / "review"
        (review / "tree").mkdir(parents=True)
        git("archive", "--output", f"{directory}/tree.tar", commit)
        with tarfile.open(f"{directory}/tree.tar") as archive:
            archive.extractall(review / "tree", filter="data")
        instructions = INSTRUCTIONS.read_text()
        for name, text in {
            "branch": branch,
            "history.diff": git(
                *("log", "--format=fuller", "--patch", "--diff-merges=separate"),
                f"{BASE}..{commit}",
            ),
            # Three dots: what the branch did, whatever happened on main meanwhile.
            "change.diff": git("diff", f"{BASE}...{commit}"),
            "rules.md": git("show", f"{BASE}:AGENTS.md"),
            "instructions.md": instructions.replace("REVIEW", str(final)).replace(
                "COMMIT", commit
            ),
        }.items():
            (review / name).write_bytes(text.encode("utf-8", "surrogateescape"))
        review.rename(final)


def read_findings(commit: str) -> list[str]:
    """Return what the checker found in a commit. Only a clear verdict counts."""
    verdict = REVIEWS / commit / "verdict.json"
    if not verdict.exists():
        message = (
            "the checker hasn't judged this commit yet. Start a fresh agent without any "
            "history, in Claude Code the agent type `checker`, with this prompt and nothing "
            f"else:\n\n    Read {REVIEWS / commit}/instructions.md and do what it says.\n\n"
            "Push again when it has finished."
        )
        raise PushRefusedError(message)
    findings: list[str] = []
    try:
        report = json.loads(verdict.read_text())
        findings = [
            f"- {finding['file']}:{finding['line']}: {finding['problem']}"
            for finding in report["findings"]
        ]
        # An empty text or object would pass for an empty list of findings.
        clear = isinstance(report["findings"], list) and report["commit"] == commit
    except ValueError, KeyError, TypeError:
        clear = False
    if not clear:
        message = f"{verdict} is no verdict on this commit. Delete it and start the checker again."
        raise PushRefusedError(message)
    return findings


def rejected_reviews(branch: str) -> list[Path]:
    return [
        verdict.parent
        for verdict in REVIEWS.glob("*/verdict.json")
        if (verdict.parent / "branch").read_text() == branch
        and is_rejection(verdict.parent.name)
    ]


def is_rejection(commit: str) -> bool:
    try:
        return bool(read_findings(commit))
    except PushRefusedError:
        return False


def forget_rejections(branch: str) -> None:
    for review in rejected_reviews(branch):
        shutil.rmtree(review)


def check_push(commit: str, remote_ref: str) -> None:
    if not remote_ref.startswith("refs/heads/"):
        message = "only branches can be pushed; nothing here checks tags"
        raise PushRefusedError(message)
    if remote_ref == MAIN:
        message = "main changes only through a pull request"
        raise PushRefusedError(message)
    is_deletion = set(commit) == {"0"}
    if is_deletion or not git("rev-list", f"{BASE}..{commit}"):
        return
    branch = remote_ref.removeprefix("refs/heads/")
    limit = ""
    if len(rejected_reviews(branch)) >= MAX_REJECTIONS:
        limit = (
            f"The checker rejected {branch} {MAX_REJECTIONS} times. Stop here and ask the user.\n"
            f"After their decision: uv run --locked python tools/push_gate.py --reset {branch}"
        )
    # A review is prepared only after these checks, so they passed if it exists.
    if not limit and not (REVIEWS / commit).exists():
        with checked_out(commit) as tree:
            run_check("fixed checks", tree, "prek", "run", "--all-files")
            run_check(
                "integration tests", tree, "pytest", "-n", "auto", "tests/integration"
            )
            scan_for_secrets(commit, tree)
        prepare_review(commit, branch)
    if (REVIEWS / commit).exists() and (findings := read_findings(commit)):
        message = "\n".join(["the checker rejected this commit:", *findings, limit])
        raise PushRefusedError(message)
    if limit:
        raise PushRefusedError(limit)
    forget_rejections(branch)
    print("push gate: checker passed", file=sys.stderr)


def main() -> int:
    for name in GIT_HOOK_VARIABLES:
        os.environ.pop(name, None)
    match sys.argv[1:]:
        case []:
            pass
        case ["--reset", branch]:
            forget_rejections(branch)
            return 0
        case _:
            print("usage: push_gate.py [--reset BRANCH]", file=sys.stderr)
            return 2
    try:
        for line in sys.stdin:
            _, commit, remote_ref, _ = line.split()
            check_push(commit, remote_ref)
    except PushRefusedError as refusal:
        print(f"push gate: REFUSED: {refusal}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
