"""End-to-end tests of the placeholder: the installed program, run as a user runs it."""

import subprocess


def run(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["citadel-placeholder", *arguments],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def test_a_name_is_greeted() -> None:
    result = run("Ada")
    assert (result.returncode, result.stdout) == (0, "Hello, Ada.\n")


def test_a_missing_name_is_an_error() -> None:
    result = run()
    assert (result.returncode, result.stdout) == (2, "")
    assert result.stderr == "error: a name is required\n"
