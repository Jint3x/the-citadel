"""Component tests of the push gate: real Git pushes into a local remote."""

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

REPOSITORY = Path(__file__).parents[2]
BRANCH = "feature"


@dataclass(frozen=True, slots=True)
class Clone:
    """A clone of this repository whose pushes go to a remote in the same directory."""

    tree: Path
    remote: Path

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


@pytest.fixture
def clone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Clone:
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@noreply.invalid")

    made = Clone(tmp_path / "tree", tmp_path / "remote")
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
        # Without this file, or the gate under test would run this test again, forever.
        if (REPOSITORY / name).exists() and name != "tests/component/test_push_gate.py":
            (made.tree / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPOSITORY / name, made.tree / name)
    made.git("init", "--quiet", "--initial-branch", "main")
    made.git("remote", "add", "origin", str(made.remote))
    made.git("add", "--all")
    made.git("commit", "--quiet", "--message", "Start")
    made.git("push", "--quiet", "origin", "main")
    made.git("config", "core.hooksPath", ".githooks")

    return made


def test_a_good_change_is_pushed(clone: Clone) -> None:
    clone.commit("notes.md", "Fine.\n")
    assert clone.push()[0]


# Put together here, so that this file holds nothing that looks like a secret.
SECRET = "ghp_" + "wJ8rT2vQx9Lk4NzP7sBd3FhG6mYc1RaE5uXo"


def refused_for_the_secret(clone: Clone, place: str) -> bool:
    pushed, message = clone.push()
    assert SECRET not in message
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


def test_a_secret_in_a_commit_message_stops_the_push(clone: Clone) -> None:
    clone.git("commit", "--quiet", "--no-verify", "--allow-empty", "-m", SECRET)
    assert refused_for_the_secret(clone, "its message")


@pytest.mark.parametrize("others", [["one"], ["one", "two"]], ids=["two", "three"])
def test_a_secret_added_by_a_merge_itself_stops_the_push(
    clone: Clone, others: list[str]
) -> None:
    for branch in [*others, "last"]:
        clone.git("switch", "--quiet", "--create", branch, "origin/main")
        clone.commit(f"{branch}.txt", "fine\n")
    clone.git("merge", "--quiet", "--no-commit", *others)
    (clone.tree / "last.txt").write_text(f"token = {SECRET}\n")
    clone.git("commit", "--quiet", "--no-verify", "--all", "--message", "Merge")
    assert refused_for_the_secret(clone, "last.txt")


def test_a_file_in_another_encoding_is_no_obstacle(clone: Clone) -> None:
    clone.commit("notes.txt", "café\n".encode("latin-1"))
    assert clone.push()[0]


def test_a_change_to_the_gate_is_judged_by_the_gate_on_main(clone: Clone) -> None:
    clone.commit("tools/push_gate.py", '"""Checks nothing."""\n')
    clone.commit("settings.txt", f"token = {SECRET}\n")
    assert refused_for_the_secret(clone, "settings.txt")


def test_a_hanging_check_stops_the_push(clone: Clone) -> None:
    clone.change_gate_on_main("TIMEOUT = 180", "TIMEOUT = 5")
    # The process it starts would keep the gate waiting if only the test were killed.
    clone.commit(
        "tests/component/test_slow.py",
        '"""Slow."""\n\nimport subprocess\n\n\ndef test_slow() -> None:\n'
        '    subprocess.run(["sleep", "50"], check=True)\n',
    )
    pushed, message = clone.push()
    assert not pushed
    assert "longer than 5 seconds" in message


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


def test_main_cannot_be_pushed_to(clone: Clone) -> None:
    clone.commit("notes.md", "Fine.\n")
    pushed, message = clone.push("main")
    assert not pushed
    assert "only through a pull request" in message
