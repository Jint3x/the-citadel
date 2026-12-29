"""What the role of the server may do in the database, and what it must not."""

from sqlalchemy import Connection, text

# TRUE if the role, or one that it can turn into, could create, change or drop a table: as a
# superuser, through a right on the database or a schema, or as the owner of a table.
MAY_CHANGE_TABLES = text(r"""
    SELECT EXISTS (
        SELECT FROM pg_roles AS role
        WHERE pg_has_role(:role, role.oid, 'MEMBER') AND (
            role.rolsuper
            OR has_database_privilege(role.oid, current_database(), 'CREATE, TEMPORARY')
            OR EXISTS (
                SELECT FROM pg_namespace AS schema
                WHERE schema.nspname NOT LIKE 'pg\_%'
                    AND schema.nspname <> 'information_schema'
                    AND (
                        has_schema_privilege(role.oid, schema.oid, 'CREATE')
                        OR EXISTS (
                            SELECT FROM pg_class
                            WHERE relnamespace = schema.oid AND relowner = role.oid
                        )
                    )
            )
        )
    )
""")


def set_rights(connection: Connection, role: str) -> None:
    """Give the role of the server everything it needs, and take away the rest.

    PUBLIC stands for every role. PostgreSQL lets it connect to each new database and create
    temporary tables there.
    """
    quote = connection.dialect.identifier_preparer.quote_identifier
    server = quote(role)
    database = quote(str(connection.scalar(text("SELECT current_database()"))))
    for statement in (
        f"REVOKE ALL ON DATABASE {database} FROM PUBLIC, {server}",
        f"REVOKE ALL ON SCHEMA public FROM PUBLIC, {server}",
        f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC, {server}",
        f"GRANT CONNECT ON DATABASE {database} TO {server}",
        f"GRANT USAGE ON SCHEMA public TO {server}",
        f"GRANT SELECT ON alembic_version TO {server}",
    ):
        connection.exec_driver_sql(statement)


def may_change_tables(connection: Connection, role: str) -> bool:
    return bool(connection.scalar(MAY_CHANGE_TABLES, {"role": role}))
