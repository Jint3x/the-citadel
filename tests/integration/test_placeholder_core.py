"""Integration tests of the placeholder's core."""

import pytest

from citadel.placeholder.core import reply


def test_surrounding_spaces_are_dropped() -> None:
    assert reply("  Ada ") == "Hello, Ada."


@pytest.mark.parametrize("name", ["", "   "], ids=["empty", "blank"])
def test_missing_name_is_refused(name: str) -> None:
    with pytest.raises(ValueError, match="a name is required"):
        reply(name)
