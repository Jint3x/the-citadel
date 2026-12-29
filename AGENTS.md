# Working on the Citadel

Read this before you change anything. It holds the tools, their settings and why they are set that way, the way a change travels to `main`, and the rules. The reason behind each numbered rule is in [rules/reasons.md](rules/reasons.md).

What is being built, which decisions stand and where code belongs is in [ARCHITECTURE.md](ARCHITECTURE.md).

Run `sh tools/setup.sh` first in every clone. It replaces uv by the pinned version, turns on the Git hooks, creates the locked environment and starts the database for the tests, and Docker before it if needed.

The program in `src/citadel` is divided into modules, from top to bottom `cli`, `gateway`, `identity`, `audit_log` and `database`. Each imports only from those below it. [ARCHITECTURE.md](ARCHITECTURE.md#where-code-belongs) says what each contains; those that don't exist yet come with the features that need them.

## Use what is proven, never write our own

**[R20]** If a major company or an established project already offers a solution as a library that is simple to use, we use it. We don't write our own version of anything important that others have solved, tested and seen attacked for years. Battle-tested code spares us bugs, and most of the checking for them.

- This holds for every part of the Citadel. It is strictest for security: identity, tokens, keys, encryption, hashes, signatures, sessions and permissions. There, take the industry standard, such as JSON Web Tokens or TLS, and a well-known, maintained library for it.
- Before you write a part that isn't specific to the Citadel, look for the standard and the library, and name in the commit message what you use. Every library follows R14.
- Write our own only if the library would limit us too much, or if the functionality is small or very custom. Say in the commit message which library you looked at and why it doesn't fit.
- That exception never covers cryptography. Encryption, hashes, signatures and token formats always come from a proven library. If you believe that none fits, stop and ask the user.

## How a change reaches main

| Step | Who | What happens |
| - | - | - |
| 1. Task | the agent that owns the job | Writes down what the change must do, and the interfaces between modules that are already agreed, without anything private and without suggesting any test. This text goes into the commit message. |
| 2. Tests | a separate test agent | Works them out from the task alone, before any code exists: at most five end-to-end tests in `tests/end_to_end`, one of [each kind](#the-five-kinds-of-tests), and integration tests in `tests/integration` for everything else. |
| 3. Code | the builder | Writes the code, and adds integration tests for what only someone who knows the code can test. |
| 4. Commit | Git hook | prek runs the fixed checks. |
| 5. Push | the push gate | Fixed checks, integration tests and the secret scan. Then the checker, a fresh agent without any history, judges the commit. A failure goes back to the builder. |
| 6. Pull request | GitHub Actions | All end-to-end and integration tests, and a security review by another fresh Claude. |
| 7. Merge | GitHub | Squashes the pull request into one commit on `main`, by itself, once both jobs have passed. |

The agent that owns the job is usually the builder as well. It starts the test agent, which commits to the same branch, and later the checker. If you can't start other agents, hand the job to an agent that can, and never judge your own commit.

Nobody approves anything, and there are no GitHub issues. A mistake on `main` is reverted through the same steps.

What you do for steps 5 to 7:

- Push. The gate runs its checks and then refuses, because the commit has no verdict yet. It prints a prompt for the checker. Start a fresh agent with exactly that prompt, in Claude Code the agent type `checker`, and push again when it has finished. Add nothing to the prompt, because the checker must not know your view. Never use a general agent for it. If your session doesn't know the type `checker`, because it started before the clone existed, let a new session do the push.
- Open a pull request, and turn on auto-merge with the squash method. Its title becomes the title of the commit on `main`, and the messages of your commits become the text below. If the branch has only one commit, that commit's own title is used.
- When a check, the checker or a job rejects the change, fix the cause and push again. The findings of the security review are annotations on its job. If you are sure that a finding is wrong, ask the user. Don't repeat a review until it happens to pass.

## Commands

| For | Command |
| - | - |
| Preparing the clone. It prints nothing if all is well. | `sh tools/setup.sh` |
| The fixed checks | `uv run --locked prek run --all-files` |
| The integration tests | `uv run --locked pytest -n auto tests/integration` |
| The end-to-end tests of your task, before the push. GitHub runs all of them. | `uv run --locked pytest -n auto tests/end_to_end/test_yours.py` |

## Rules

- **[R10]** One feature is one branch, one pull request and one commit on `main`. `main` changes in no other way.
- **[R11]** The commit message says what the task was and gives the reasons that the checker needs. The test agent sees the task and not the code, and beyond the five kinds of tests nobody tells it what to test. If an interface is settled only while the code is being written, the test agent adds the integration tests for it afterwards. It then learns the interface, but still not the code. The builder doesn't change any test of the test agent and writes no end-to-end tests; if a test contradicts the task, say so and hand it back to the test agent. If the checker finds that a test is missing or superfluous, pass its finding to the test agent word for word. That is the only other hint a test agent gets.
- **[R12]** End-to-end and integration tests are the proof that something works.
  - A feature, which is one commit on `main`, adds at most five end-to-end tests: one of each kind in [The five kinds of tests](#the-five-kinds-of-tests). Every case of a parametrized test counts as one, and so does every different case that a test goes through in a loop.
  - Everything else is an integration test. It runs several of our real modules together with the real test database, without starting the whole server as a program.
  - Together they are strict. They cover every function that the task describes and every kind of mistake that is possible with it, but not every variation of an input.
  - Each integration test catches a mistake that no other test catches. Cases that the program handles in the same way for the same reason get one or two representatives.
  - The guideline is about 20 integration tests per feature, counted like the end-to-end tests. Whoever adds clearly more gives the reason in the commit message.
  - Unit tests are not used for now.
  - Whoever changes, deletes or skips an existing test gives the reason in the commit message, and the checker judges it.
- **[R13]** Every silenced finding (`noqa`, a type-check ignore, a skipped test, an ignored import, a loosened setting) has its justification beside it.
- **[R14]** Everything is pinned exactly: packages, tools, GitHub Actions (by full commit SHA) and container images. A version must be at least three days old, security updates included, and nothing is updated on its own. Don't use `exclude-newer-package`.
- **[R15]** Never go around the push gate: no `--no-verify`, no commits through GitHub's API, no changed hook path, no verdict that the checker didn't write. When the secret scan finds something, stop and ask the user before anything is pushed. After three rejections of a branch by the checker, stop as well and ask the user.
- **[R16]** This repository is public, and so is its history. No secrets, email addresses, personal details, claude.ai links, live endpoints or real grants, neither in files nor in commit messages, pull requests or test data. Leave out the session link that Claude Code adds to commits and pull requests by itself. Commit with a `noreply` address.
- **[R17]** Respect the module boundaries, and don't import modules at runtime, for example through `importlib`. The one exception is Alembic, which loads the files that change the database's tables by itself. Those files import nothing from `citadel`.
- **[R18]** The user decides on a new tool, a new check or a looser setting of the pipeline. When one changes, change its description here in the same pull request. Versions don't belong in this file; they are in `uv.lock`, `pyproject.toml` and the workflow. The libraries of the Citadel itself are not meant here: the agents choose them under R20.
- **[R19]** Build only what the user has asked for, and respect the status of each point in [ARCHITECTURE.md](ARCHITECTURE.md): follow what is decided, and ask the user before you build on what is proposed or open.
- **[R21]** A folder with specifics of its own has its own `AGENTS.md`. It says what is unusual there, how the folder is connected to other parts, and why things are the way they are. Read it before you work in that folder, because not every agent loads it by itself. Whoever changes the folder keeps it true in the same pull request. Beside it lies a `CLAUDE.md` with the single line `@AGENTS.md`, which is the file that Claude Code loads. A folder without specifics needs neither, and what this file already says isn't repeated there.

## The five kinds of tests

A feature gets one end-to-end test of each kind, which goes through the most important case. The integration tests cover the other mistakes of the same five kinds.

| Kind | What the test shows |
| - | - |
| 1. Happy path | The feature is used as intended, from start to finish, and does what it should. |
| 2. Wrong input | Something is missing, malformed or unknown. It is refused with a clear error, and nothing changes. |
| 3. Not allowed | Someone without the right key or permission tries it. It is refused, the refusal is counted, and nothing changes. |
| 4. Failure and recovery | The database goes away or the server restarts in the middle. Nothing is lost or half done, and afterwards it works again. |
| 5. Limits and simultaneous use | The feature is used repeatedly, at its limits or by several agents at once, and still gives the right result. |

- The test agent decides by itself what exactly each test does.
- The docstring of an end-to-end test names its kind.
- If a kind makes no sense for a feature, the test agent leaves it out and gives the reason in the message of its commit.

## Tools

All Python tools are in the `dev` dependency group. Production installs with `uv sync --locked --no-dev`, so nobody can abuse a checking tool there.

| Tool | Job | Settings, and why |
| - | - | - |
| uv | packages and Python itself | `required-version` pins uv too, because another version could resolve differently. `exclude-newer = "3 days"` refuses any package younger than that, because most malicious releases are discovered within days. Always `--locked`, so that nothing changes silently. `.python-version` names the exact Python, patch release included. |
| Ruff | linter and formatter | Its default rules. Add a rule only after a real mistake that it would have caught, because every other rule costs time and teaches agents to silence it. |
| Pyrefly | types | `preset = "strict"` in `pyrefly.toml`. Without a configuration it uses a weak preset that misses obvious errors. |
| Import Linter | module boundaries | Contracts in `pyproject.toml`: layers for now. When the `identity` module exists, a `protected` contract lets only that module touch keys and permissions. It can't see runtime imports, hence R17. |
| pytest | tests | `strict = true`, so that a mistyped marker or setting is an error and doesn't pass unnoticed. |
| pytest-timeout | time limit | Every test has a limit, because a hanging test would block the pipeline. |
| pytest-xdist | parallel tests | One process per CPU. |
| Docker Compose | the database for tests and trials | `compose.yaml` starts the PostgreSQL that production will use, pinned by digest, on this machine only and with its data in memory. It names the addresses. One container is enough for every clone and every run, because each test makes a database of its own in it. |
| prek | runs the fixed checks | `prek.toml` is the only list of them, used at the commit and in the push gate. It runs only tools from `uv.lock` and fetches no hooks from other repositories. |
| Betterleaks | secret scan | Scans every commit of the push and its message, because a secret that was removed again stays in the history. It reads the history as plain text and not in its own mode for diffs, which skips files by their name, such as images and lock files. `--no-allow-signatures`, so that a comment in the code can't silence it. `--redact`, so that the secret doesn't end up in a log. Never use `--validate` or `--analyze`: they send the secret out. |
| Dependabot | warnings about vulnerable packages | Alerts only. Its automatic updates would skip the three days. |

## The push gate

`.githooks/pre-push` runs `tools/push_gate.py`. It checks the exact commit in a directory of its own, so that uncommitted files don't count. It exists because a push to a public repository can't be taken back.

- It is a Git hook and not a Claude Code hook, because cloud threads of a Claude project don't run the Claude Code hooks of a repository. It also works for every other agent.
- The hook takes the gate and the checker's instructions from `main`. A change to them is therefore judged by the old version, and takes effect after the merge. The hook itself, `tools/setup.sh` and the checker's agent file come from the branch. If the gate itself is broken and blocks its own repair, ask the user.
- Git refuses the push unless the gate ends successfully, so a crash, a timeout or an unclear verdict stops the push as well.
- Only branches can be pushed. Nothing checks tags yet.

**The checker** follows `tools/checker.md`. The gate lays out the commit for it in a directory of its own: every commit of the change, the repository as it would be, and the rules on `main`. `.claude/agents/checker.md` pins its model and leaves it no shell, so it only reads. With a shell it ran the tests again with bugs of its own, and one round took up to 27 minutes; reading alone took 2. What shows only when something runs is left to the tests. It looks for secrets as well, because the scanner only knows patterns. A verdict counts for exactly one commit. After three rejections of a branch the gate stays closed until the user has decided.

**To change later: the place of the checker.** It works in the builder's container because the user wants every change judged before it is public. There, a program can't start a Claude of its own, because cloud containers keep model credentials away from commands. So the builder starts the checker. The gate notices a missing, unclear or outdated verdict, but it can't tell who wrote it, and an agent with a shell can skip a Git hook altogether. A checker that runs outside the container, for example as a required job on GitHub, closes that gap.

## On GitHub

`.github/workflows/pull-request.yml` has two jobs, and `.github/rulesets/main.json` is a copy of the rule on `main` that requires them. The rule itself is set in the repository settings; change both together.

- `end-to-end` runs all end-to-end tests and then all integration tests, each in parallel, and should take less than four minutes. Above that, split it over two machines, later four. The integration tests have already passed in the push gate, but an agent can skip a Git hook. The two run one after the other, because pytest refuses two test files of the same name in one run. Each test process gets its own server and its own empty database, tests never wait for a fixed time, and they reach nothing but our own test server and its database. Outside services such as Hugging Face are faked. It runs on GitHub because the containers would need too much setup.
- `security-review` runs Claude Code's own `/security-review` with an unchanged prompt. It blocks the merge on every finding, and also when Claude crashes, isn't signed in or gives no report. Its token for GitHub can only read, and its token for Claude is the repository secret `CLAUDE_CODE_OAUTH_TOKEN`.
- Pull requests from forks fail without starting Claude, so that strangers can't use the subscription.
- A new push cancels the run of the old one.
- GitHub runs the workflow as the pull request defines it, so a pull request can weaken its own jobs. Until such files are protected, only the checker looks out for that.
