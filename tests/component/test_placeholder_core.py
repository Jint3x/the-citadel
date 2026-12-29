"""Nothing runs this folder any more. The first feature deletes it.

The push gate that judged the move to tests/integration still ran this folder, and
refuses a commit without a test in it.
"""

from citadel.placeholder.core import reply


def test_surrounding_spaces_are_dropped() -> None:
    assert reply("  Ada ") == "Hello, Ada."
