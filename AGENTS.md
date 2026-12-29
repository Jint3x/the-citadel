# Working on the Citadel

Read this before you change anything. It holds the tools, their settings and why they are set that way, the way a change travels to `main`, and the rules. The reason behind each numbered rule is in [rules/reasons.md](rules/reasons.md).

Run `sh tools/setup.sh` first in every clone. It replaces uv by the pinned version, turns on the Git hooks and creates the locked environment.

The repository holds only a placeholder so far (`src/citadel/placeholder` and its tests), so that every check has something to run on. The first real feature replaces it.

## How a change reaches main

| Step | Who | What happens |
| - | - | - |
| 1. Task | the agent that owns the job | Writes down what the change must do, without anything private. This text goes into the commit message. |
| 2. End-to-end tests | a separate test agent | Writes them in `tests/end_to_end` from the task alone, before any code exists. |
| 3. Code | the builder | Writes the code and the component tests in `tests/component`. |
| 4. Commit | Git hook | prek runs the fixed checks. |
| 5. Push | the push gate | Fixed checks, component tests and the secret scan, in your container. |
| 6. Pull request | GitHub Actions | All end-to-end tests, the checker and a security review. The last two are fresh Claudes without any history. A failure goes back to the builder. |
| 7. Merge | GitHub | Squashes the pull request into one commit on `main`, by itself, once all three jobs have passed. |

Nobody approves anything, and there are no GitHub issues. A mistake on `main` is reverted through the same steps.

What you do for steps 5 to 7:

- Push. The gate takes about half a minute.
- Open a pull request whose title is the commit message you want on `main`, and turn on auto-merge with the squash method.
- When a job fails, fix the cause and push again. The findings of the checker and the security review are annotations on their jobs. If you are sure that a finding is wrong, ask the user. Don't run a review again until it happens to pass.

## Rules

- **[R10]** One feature is one branch, one pull request and one commit on `main`. `main` changes in no other way.
- **[R11]** The commit message says what the task was and gives the reasons that the checker needs. The test agent sees the task and not the code. The builder doesn't write or change end-to-end tests; if one contradicts the task, say so and hand it back to the test agent.
- **[R12]** End-to-end and component tests are the proof that something works. Unit tests are not used for now. Whoever changes, deletes or skips an existing end-to-end test gives the reason in the commit message, and the checker judges it.
- **[R13]** Every silenced finding (`noqa`, a type-check ignore, a skipped test, an ignored import, a loosened setting) has its justification beside it.
- **[R14]** Everything is pinned exactly: packages, tools, GitHub Actions (by full commit SHA) and container images. A version must be at least three days old, security updates included, and nothing is updated on its own. Don't use `exclude-newer-package`.
- **[R15]** Never go around the push gate: no `--no-verify`, no commits through GitHub's API, no changed hook path. When the secret scan finds something, stop and ask the user before anything is pushed. After three rejections of a pull request by the checker, stop as well and ask the user.
- **[R16]** This repository is public, and so is its history. No secrets, email addresses, personal details, claude.ai links, live endpoints or real grants, neither in files nor in commit messages, pull requests or test data. Commit with a `noreply` address.
- **[R17]** Respect the module boundaries, and don't import modules at runtime, for example through `importlib`.
- **[R18]** The user decides on a new tool, a new check or a looser setting. When one changes, change its description here in the same pull request. Versions don't belong in this file; they are in `uv.lock`, `pyproject.toml` and the workflow.

## Tools

All Python tools are in the `dev` dependency group. Production installs with `uv sync --locked --no-dev`, so nobody can abuse a checking tool there.

| Tool | Job | Settings, and why |
| - | - | - |
| uv | packages and Python itself | `required-version` pins uv too, because another version could resolve differently. `exclude-newer = "3 days"` refuses any package younger than that, because most malicious releases are discovered within days. Always `--locked`, so that nothing changes silently. `.python-version` names the exact Python, patch release included. |
| Ruff | linter and formatter | Its default rules. Add a rule only after a real mistake that it would have caught, because every other rule costs time and teaches agents to silence it. |
| Pyrefly | types | `preset = "strict"` in `pyrefly.toml`. Without a configuration it uses a weak preset that misses obvious errors. |
| Import Linter | module boundaries | Contracts in `pyproject.toml`: layers for now. When the authentication module exists, a `protected` contract lets only that module touch keys and grants. It can't see runtime imports, hence R17. |
| pytest | tests | `strict = true`, so that a mistyped marker or setting is an error and doesn't pass unnoticed. |
| pytest-timeout | time limit | Every test has a limit, because a hanging test would block the pipeline. |
| pytest-xdist | parallel tests | One process per CPU. |
| prek | runs the fixed checks | `prek.toml` is the only list of them, used at the commit and in the push gate. It runs only tools from `uv.lock` and fetches no hooks from other repositories. |
| Betterleaks | secret scan | Scans every commit of the push and its message, because a secret that was removed again stays in the history. It reads the history as plain text and not in its own mode for diffs, which skips files by their name, such as images and lock files. `--no-allow-signatures`, so that a comment in the code can't silence it. `--redact`, so that the secret doesn't end up in a log. Never use `--validate` or `--analyze`: they send the secret out. |
| Dependabot | warnings about vulnerable packages | Alerts only. Its automatic updates would skip the three days. |

## The push gate

`.githooks/pre-push` runs `tools/push_gate.py`. It checks the exact commit in a directory of its own, so that uncommitted files don't count. It exists because a push to a public repository can't be taken back.

- It is a Git hook and not a Claude Code hook, because cloud threads of a Claude project don't run the Claude Code hooks of a repository. It also works for every other agent.
- The hook takes the gate from `main`. A change to it is therefore judged by the old version, and takes effect after the merge. If the gate itself is broken and blocks its own repair, ask the user.
- Git refuses the push unless the gate ends successfully, so a crash or a timeout stops the push as well.
- Only branches can be pushed. Nothing checks tags yet.
- The gate runs in the builder's own container, so it can't stop an agent that goes around it on purpose.

## On GitHub

`.github/workflows/pull-request.yml` has three jobs, and `.github/rulesets/main.json` is a copy of the rule on `main` that requires them. The rule itself is set in the repository settings; change both together.

- `end-to-end` runs all end-to-end tests in parallel and should take less than four minutes. Above that, split it over two machines, later four. Each test process gets its own server and its own empty database, tests never wait for a fixed time, and they reach nothing but our own test server. Outside services such as Hugging Face are faked. It runs on GitHub because the containers would need too much setup.
- `checker` follows `.github/checker.md`. It gets the commits, the change and the rules, has no shell and can only read. Its instructions and the rules come from `main`, so that a change to them can't approve itself. It runs here and not before the push, because cloud containers keep the credentials of a model away from the commands in them.
- `security-review` runs Claude Code's own `/security-review` with an unchanged prompt.
- The two reviews share `.github/actions/claude-review`. It blocks the merge on every finding, and also when Claude crashes, isn't signed in or gives no report. The model is pinned like everything else. Their token for GitHub can only read, and their token for Claude is the repository secret `CLAUDE_CODE_OAUTH_TOKEN`.
- Pull requests from forks fail without starting Claude, so that strangers can't use the subscription.
- A new push cancels the run of the old one.
- GitHub runs the workflow as the pull request defines it, so a pull request can weaken its own jobs. Until such files are protected, only the checker looks out for that.
