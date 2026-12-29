# Integration tests

These tests import our modules and run them together in the test process, with the real PostgreSQL. They run before every push, so they have to stay fast: `uv run --locked pytest -n auto tests/integration`.

- **The container of `compose.yaml` is shared** with every other clone and test run on the machine, so never stop it, and leave nothing in it. Every test that needs a database has one of its own. An outage is played by closing its connections.
- **Every database has two roles of its own,** with random names and passwords. That proves that no name is built in, and a password in the output can't be mistaken for a word. The roles in `compose.yaml` have no password, so they can't show this.
- **Several preparations at once run in processes of their own,** because Alembic doesn't work in several threads.
- **A single key can be made known to the gateway,** see `OneKey` in `test_gateway.py`. It shows that a refusal comes from the missing key and not from something else that is broken.
- **No test here starts `citadel serve` successfully,** because it runs until a signal comes, and that would also reach the test process. `create_server` in a thread does the same, see `answering`. The end-to-end tests start the program itself.
- **Every test file has its own helpers.** Pyrefly doesn't find a module that several test files share.
