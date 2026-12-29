# The database

The only module that opens a connection to PostgreSQL.

## Two database roles

| Role | Named in | May |
| - | - | - |
| The migration role | `CITADEL_DATABASE_MIGRATION` | Everything. It owns the database and the tables, and only `citadel database prepare` uses it. |
| The role of the server | `CITADEL_DATABASE` | Only what `rights.py` gives it. The server and all other commands use it. |

So the server can't create, change or drop a table, even if its code has a bug.

- `set_rights` runs at every `prepare`. It first takes everything away from the role of the server and from PUBLIC, which stands for every role, and then gives what the list says. PostgreSQL lets PUBLIC create temporary tables in every new database, for example.
- **A new table needs its rights in that list.** Without them the server can't read it.
- `may_change_tables` finds what `set_rights` can't take away, for example because both addresses name the same role, or because the role of the server is a member of another one. Then `prepare` fails, and the server doesn't start.
- A role that is no longer used for the server keeps its rights until somebody drops it.

## Migrations

- `migrations/` belongs to Alembic, which loads its files by itself at runtime (the exception in R17). They import nothing from `citadel`. There is no `alembic.ini`: `versions.py` holds the settings, and new files are written by hand.
- `prepare_database` runs the migrations, the rights and the check in one transaction. PostgreSQL can undo changes of tables, so a failure leaves nothing behind. This is why `env.py` gets its connection from outside and doesn't open one.
- The server starts only if the version in the table `alembic_version` is exactly the one that this program needs.

## Writing

`transaction` takes one lock for the whole database, so only one program writes at a time. The chained record needs that: two writers at once could otherwise give two entries the same place. `prepare` takes the same lock, so tables never change in the middle of a write.

## Messages never contain the address

The errors of `psycopg` and SQLAlchemy name the host, the role and the database. `DatabaseError` holds our own words instead, and every error that is on its way to the user goes through `explained`. For a refused connection PostgreSQL's client gives no error code, so `REFUSALS` recognises the text. An unknown text becomes "it can't be reached".
