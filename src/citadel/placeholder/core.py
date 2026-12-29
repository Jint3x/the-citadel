"""The rule behind the placeholder."""


def reply(name: str) -> str:
    """Return the greeting for ``name``."""
    if not name.strip():
        message = "a name is required"
        raise ValueError(message)
    return f"Hello, {name.strip()}."
