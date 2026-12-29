# End-to-end tests

These tests start the installed program, `citadel`, in a process of its own and import nothing from it. What they may contain is in the [root AGENTS.md](../../AGENTS.md#the-five-kinds-of-tests).

- **The environment of the program is made by hand.** It holds no `PYTHON…` setting, because `PYTHONUNBUFFERED`, which cloud containers set, once hid that a program didn't flush the line with its address. It also holds no address but the ones that the test gives.
- **Every test has a database and two roles of its own,** with random passwords, so that a test can look for them in the output. The container of `compose.yaml` is shared with every other clone and test run on the machine, so never stop it, and leave nothing in it.
- **Port 8420 is taken by one test only,** which holds a lock in PostgreSQL meanwhile, so that two runs on one machine don't get in each other's way. A server that somebody has started by hand on 8420 makes the test fail.
- **The output of the server goes into files,** because nobody reads a pipe while the test is busy, and a full pipe stops the server.
