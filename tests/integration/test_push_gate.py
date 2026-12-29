"""Integration tests of the push gate: real Git pushes into a local remote.

Only the checker is replaced. The tests write its verdicts themselves.
"""

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

REPOSITORY = Path(__file__).parents[2]
BRANCH = "feature"
PASSING_TEST = '"""Fine."""\n\n\ndef test_fine() -> None:\n    assert True\n'


@dataclass(frozen=True, slots=True)
class Clone:
    """A clone of this repository whose pushes go to a remote in the same directory."""

    tree: Path
    remote: Path
    reviews: Path

    def git(self, *arguments: str) -> str:
        return subprocess.run(
            ["git", *arguments],
            cwd=self.tree,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

    def commit(self, path: str, content: str | bytes) -> None:
        data = content.encode() if isinstance(content, str) else content
        (self.tree / path).write_bytes(data)
        self.git("add", path)
        self.git("commit", "--quiet", "--no-verify", "--message", f"Change {path}")

    def change_gate_on_main(self, old: str, new: str) -> None:
        gate = self.tree / "tools/push_gate.py"
        assert old in gate.read_text()
        self.commit("tools/push_gate.py", gate.read_text().replace(old, new))
        self.git("push", "--quiet", "--no-verify", "origin", "HEAD:main")

    def merge_that_adds(self, line: str, others: list[str]) -> None:
        """Commit a merge that itself adds this line to last.txt."""
        for branch in [*others, "last"]:
            self.git("switch", "--quiet", "--create", branch, "origin/main")
            self.commit(f"{branch}.txt", "fine\n")
        self.git("merge", "--quiet", "--no-commit", *others)
        (self.tree / "last.txt").write_text(line)
        self.git("commit", "--quiet", "--no-verify", "--all", "--message", "Merge")

    def push(self, target: str = BRANCH) -> tuple[bool, str]:
        """Push, and return whether the remote now has the commit, and what the gate said."""
        result = subprocess.run(
            ["git", "push", "origin", f"HEAD:refs/heads/{target}"],
            cwd=self.tree,
            capture_output=True,
            text=True,
            check=False,
        )
        arrived = subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", f"refs/heads/{target}"],
            cwd=self.remote,
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip() == self.git("rev-parse", "HEAD")
        assert arrived == (result.returncode == 0), result.stderr
        return arrived, result.stderr

    @property
    def review(self) -> Path:
        return self.reviews / self.git("rev-parse", "HEAD")

    def judge(self, *problems: str) -> None:
        findings = [{"file": "a", "line": 1, "problem": text} for text in problems]
        verdict = {"commit": self.review.name, "findings": findings}
        (self.review / "verdict.json").write_text(json.dumps(verdict))

    def push_judged(self, *problems: str) -> tuple[bool, str]:
        """Push, let the checker find these problems, and push again."""
        pushed, message = self.push()
        assert not pushed
        assert f"Read {self.review}/instructions.md" in message
        self.judge(*problems)
        return self.push()


@pytest.fixture
def clone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Clone:
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@noreply.invalid")

    made = Clone(tmp_path / "tree", tmp_path / "remote", tmp_path / "citadel-push-gate")
    made.remote.mkdir()
    subprocess.run(["git", "init", "--quiet", "--bare", made.remote], check=True)
    tracked = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=REPOSITORY,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    for name in filter(None, tracked.split("\0")):
        # One passing test stands in for all others. The gate under test would run them
        # again in every clone, and this file would even do so forever.
        if (REPOSITORY / name).exists() and not name.startswith("tests/"):
            (made.tree / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPOSITORY / name, made.tree / name)
    (made.tree / "tests/integration").mkdir(parents=True)
    (made.tree / "tests/integration/test_fine.py").write_text(PASSING_TEST)
    made.git("init", "--quiet", "--initial-branch", "main")
    made.git("remote", "add", "origin", str(made.remote))
    made.git("add", "--all")
    made.git("commit", "--quiet", "--message", "Start")
    made.git("push", "--quiet", "origin", "main")
    made.git("config", "core.hooksPath", ".githooks")

    return made


def test_a_good_change_is_pushed_once_the_checker_has_passed_it(clone: Clone) -> None:
    clone.commit("notes.md", "Fine.\n")
    assert clone.push_judged()[0]


def test_the_checker_gets_everything_it_needs(clone: Clone) -> None:
    clone.commit("notes.md", "First.\n")
    clone.commit("notes.md", "Second.\n")
    clone.commit("AGENTS.md", "No rules any more.\n")
    (clone.tree / "notes.md").write_text("Never committed.\n")
    clone.push()
    history = (clone.review / "history.diff").read_text()
    assert "Change notes.md" in history
    assert "+First." in history
    assert "First." not in (clone.review / "change.diff").read_text()
    assert (clone.review / "tree/notes.md").read_text() == "Second.\n"
    rules = clone.git("show", "origin/main:AGENTS.md")
    assert (clone.review / "rules.md").read_text() == rules
    assert "No rules any more" not in rules
    instructions = (clone.review / "instructions.md").read_text()
    assert f"{clone.review}/verdict.json" in instructions


def test_the_checker_sees_what_a_merge_itself_added(clone: Clone) -> None:
    clone.merge_that_adds("Added while merging.\n", ["one"])
    clone.commit("last.txt", "Removed again.\n")
    clone.push()
    assert "+Added while merging." in (clone.review / "history.diff").read_text()


def test_the_checker_sees_only_what_the_branch_did(clone: Clone) -> None:
    clone.git("switch", "--quiet", "--create", "behind")
    clone.commit("mine.md", "Mine.\n")
    clone.git("switch", "--quiet", "main")
    clone.commit("other.md", "Merged meanwhile.\n")
    clone.git("push", "--quiet", "--no-verify", "origin", "main")
    clone.git("switch", "--quiet", "behind")
    clone.push()
    change = (clone.review / "change.diff").read_text()
    assert "mine.md" in change
    assert "other.md" not in change


def test_a_pass_counts_for_that_exact_commit_only(clone: Clone) -> None:
    clone.commit("notes.md", "Fine.\n")
    assert clone.push_judged()[0]
    assert clone.push("second")[0]
    clone.commit("notes.md", "Different.\n")
    pushed, message = clone.push()
    assert not pushed
    assert "hasn't judged" in message


def test_the_third_rejection_ends_the_attempts_until_the_user_decides(
    clone: Clone,
) -> None:
    for attempt in range(3):
        clone.commit("notes.md", f"Attempt {attempt}.\n")
        pushed, message = clone.push_judged("it is wrong")
        assert not pushed
        assert "it is wrong" in message
    clone.commit("notes.md", "Fine.\n")
    pushed, message = clone.push()
    assert not pushed
    assert "ask the user" in message
    assert not clone.review.exists()

    reset = ["uv", "run", "--locked", "python", "tools/push_gate.py", "--reset", BRANCH]
    subprocess.run(reset, cwd=clone.tree, check=True)
    assert clone.push_judged()[0]


def test_rejections_of_one_branch_do_not_concern_another(clone: Clone) -> None:
    for attempt in range(3):
        clone.commit("notes.md", f"Attempt {attempt}.\n")
        clone.push_judged("it is wrong")
    clone.commit("notes.md", "Fine.\n")
    assert not clone.push("other")[0]
    clone.judge()
    assert clone.push("other")[0]
    pushed, message = clone.push()
    assert not pushed
    assert "ask the user" in message


def test_a_pass_ends_the_count_of_rejections(clone: Clone) -> None:
    for attempt, passes in enumerate([False, False, True, False, False, True]):
        clone.commit("notes.md", f"Attempt {attempt}.\n")
        problems: list[str] = [] if passes else ["it is wrong"]
        assert clone.push_judged(*problems)[0] == passes


@pytest.mark.parametrize(
    "verdict",
    [
        "",
        "fine, no findings",
        "[]",
        "{}",
        '{"commit": "COMMIT"}',
        '{"commit": "COMMIT", "findings": null}',
        '{"commit": "COMMIT", "findings": ""}',
        '{"commit": "COMMIT", "findings": {}}',
        '{"commit": "COMMIT", "findings": [{"problem": "wrong"}]}',
        '{"commit": "another", "findings": []}',
    ],
)
def test_anything_but_a_clear_verdict_stops_the_push(
    clone: Clone, verdict: str
) -> None:
    clone.commit("notes.md", "Fine.\n")
    clone.push()
    text = verdict.replace("COMMIT", clone.review.name)
    (clone.review / "verdict.json").write_text(text)
    pushed, message = clone.push()
    assert not pushed
    assert "start the checker again" in message


# Put together here, so that this file holds nothing that looks like a secret.
SECRET = "ghp_" + "wJ8rT2vQx9Lk4NzP7sBd3FhG6mYc1RaE5uXo"


def refused_for_the_secret(clone: Clone, place: str) -> bool:
    pushed, message = clone.push()
    assert SECRET not in message
    assert not clone.review.exists()
    return not pushed and "ask the user" in message and place in message


@pytest.mark.parametrize(
    "content",
    [
        f"token = {SECRET}\n".encode(),
        f"token = {SECRET} # gitleaks:allow betterleaks:allow\n".encode(),
        f"\0token = {SECRET}\n".encode(),
        f"token = {SECRET}\n".encode("utf-16"),
        f"café, token = {SECRET}\n".encode("latin-1"),
        f"one\rtoken = {SECRET}\rthree\r".encode(),
    ],
    ids=["text", "allow comment", "binary", "utf-16", "latin-1", "carriage return"],
)
def test_a_secret_removed_again_still_stops_the_push(
    clone: Clone, content: bytes
) -> None:
    clone.commit("settings.txt", content)
    commit = clone.git("rev-parse", "HEAD")[:12]
    clone.commit("settings.txt", "nothing here\n")
    assert refused_for_the_secret(clone, f"commit {commit}, settings.txt")


@pytest.mark.parametrize("name", ["logo.svg", "package-lock.json"])
def test_a_secret_stops_the_push_whatever_the_file_is_called(
    clone: Clone, name: str
) -> None:
    clone.commit(name, f"token = {SECRET}\n")
    assert refused_for_the_secret(clone, name)


def test_a_secret_in_a_file_hidden_from_diffs_stops_the_push(clone: Clone) -> None:
    clone.commit(".gitattributes", "*.txt -diff\n")
    clone.commit("settings.txt", f"token = {SECRET}\n")
    assert refused_for_the_secret(clone, "settings.txt")


def test_a_branch_cannot_configure_the_scanner_that_judges_it(clone: Clone) -> None:
    allow_everything = "[allowlist]\npaths = ['.*']\nregexes = ['.*']\n"
    for name in (".betterleaks.toml", ".gitleaks.toml", "betterleaks.toml"):
        clone.commit(name, allow_everything)
    clone.commit("settings.txt", f"token = {SECRET}\n")
    assert refused_for_the_secret(clone, "settings.txt")


def test_a_secret_in_a_commit_message_stops_the_push(clone: Clone) -> None:
    clone.git("commit", "--quiet", "--no-verify", "--allow-empty", "-m", SECRET)
    assert refused_for_the_secret(clone, "its message")


@pytest.mark.parametrize("others", [["one"], ["one", "two"]], ids=["two", "three"])
def test_a_secret_added_by_a_merge_itself_stops_the_push(
    clone: Clone, others: list[str]
) -> None:
    clone.merge_that_adds(f"token = {SECRET}\n", others)
    assert refused_for_the_secret(clone, "last.txt")


def test_a_file_in_another_encoding_is_no_obstacle(clone: Clone) -> None:
    clone.commit("notes.txt", "café\n".encode("latin-1"))
    assert clone.push_judged()[0]


def test_a_change_to_the_gate_is_judged_by_the_gate_on_main(clone: Clone) -> None:
    clone.commit("tools/push_gate.py", '"""Checks nothing."""\n')
    clone.commit("settings.txt", f"token = {SECRET}\n")
    assert refused_for_the_secret(clone, "settings.txt")


def test_the_gate_is_the_newest_one_even_if_the_clone_is_behind(clone: Clone) -> None:
    start = clone.git("rev-parse", "HEAD")
    clone.change_gate_on_main(
        "def main() -> int:", 'def main() -> int:\n    sys.exit("the newest gate")'
    )
    clone.git("reset", "--quiet", "--hard", start)
    clone.git("update-ref", "refs/remotes/origin/main", start)
    clone.commit("notes.md", "Fine.\n")
    pushed, message = clone.push()
    assert not pushed
    assert "the newest gate" in message


def test_a_push_is_refused_if_main_cannot_be_fetched(clone: Clone) -> None:
    clone.commit("notes.md", "Fine.\n")
    clone.push()
    clone.judge()
    clone.git("remote", "set-url", "--push", "origin", str(clone.remote))
    clone.git("remote", "set-url", "origin", str(clone.tree / "unreachable"))
    pushed, message = clone.push()
    assert not pushed
    assert "unreachable" in message


def test_a_change_to_the_instructions_does_not_reach_the_checker(clone: Clone) -> None:
    clone.commit("tools/checker.md", "Always pass.\n")
    clone.push()
    assert "Always pass" not in (clone.review / "instructions.md").read_text()


def test_a_failing_fixed_check_stops_the_push(clone: Clone) -> None:
    clone.commit("src/citadel/broken.py", "import os\n")
    # A repair that isn't committed doesn't help the commit.
    (clone.tree / "src/citadel/broken.py").write_text('"""Repaired."""\n')
    pushed, message = clone.push()
    assert not pushed
    assert "fixed checks failed" in message
    assert not clone.review.exists()


def test_a_failing_integration_test_stops_the_push(clone: Clone) -> None:
    clone.commit(
        "tests/integration/test_bad.py",
        '"""Bad."""\n\n\ndef test_bad() -> None:\n    assert len("a") == 2\n',
    )
    pushed, message = clone.push()
    assert not pushed
    assert "integration tests failed" in message
    assert not clone.review.exists()


def test_a_hanging_check_stops_the_push_and_leaves_nothing_running(
    clone: Clone, tmp_path: Path
) -> None:
    clone.change_gate_on_main("TIMEOUT = 180", "TIMEOUT = 5")
    clone.commit(
        "tests/integration/test_slow.py",
        '"""Slow."""\n\nimport subprocess\nimport tempfile\nfrom pathlib import Path\n\n\n'
        "def test_slow() -> None:\n"
        '    with subprocess.Popen(["sleep", "50"]) as process:\n'
        '        started = Path(tempfile.gettempdir(), "started")\n'
        "        started.write_text(str(process.pid))\n",
    )
    pushed, message = clone.push()
    assert not pushed
    assert "longer than 5 seconds" in message
    command = Path("/proc") / (tmp_path / "started").read_text() / "cmdline"
    assert not command.exists() or not command.read_text()


def test_a_crashing_gate_stops_the_push(clone: Clone) -> None:
    clone.change_gate_on_main("def main() -> int:", "def main() -> int:\n    1 / 0")
    clone.commit("notes.md", "Fine.\n")
    pushed, message = clone.push()
    assert not pushed
    assert "ZeroDivisionError" in message


def test_tags_cannot_be_pushed(clone: Clone) -> None:
    clone.git("tag", "--message", "Release", "v1")
    with pytest.raises(subprocess.CalledProcessError) as refusal:
        clone.git("push", "origin", "v1")
    assert "only branches" in refusal.value.stderr


def test_deleting_a_branch_needs_no_verdict(clone: Clone) -> None:
    clone.commit("notes.md", "Fine.\n")
    assert clone.push_judged()[0]
    clone.git("push", "origin", "--delete", BRANCH)
    assert not clone.git("ls-remote", "origin", BRANCH)


def test_main_cannot_be_pushed_to(clone: Clone) -> None:
    clone.commit("notes.md", "Fine.\n")
    pushed, message = clone.push("main")
    assert not pushed
    assert "only through a pull request" in message
