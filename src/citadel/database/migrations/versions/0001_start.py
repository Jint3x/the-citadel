"""The first version, still without tables of ours.

It exists so that a prepared database has a version, and the server can tell it from one that
nobody has prepared.
"""

revision = "0001"
down_revision = None


def upgrade() -> None:
    """Change nothing."""
