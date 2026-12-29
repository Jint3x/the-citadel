"""Alembic loads this file by itself and runs it, to run the migrations.

The caller brings the connection and its transaction, so that all migrations and the rights
that follow them happen together or not at all.
"""

from alembic import context

context.configure(connection=context.config.attributes["connection"])
with context.begin_transaction():
    context.run_migrations()
