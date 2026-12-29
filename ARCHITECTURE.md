# Architecture of The Citadel

Read this before you plan a feature or decide where code goes. It holds the structure, the decisions behind it and the order of building. How a change gets into `main` is in [AGENTS.md](AGENTS.md).

The Citadel is one flexible and secure system for a whole digital life. People and agents connect to it from any phone, computer, container or web page, and each of them reaches only what they have permission for. Agents do the work, and deterministic code does the checks.

**Nothing of it is built yet.** The repository holds only the pipeline and a placeholder.

## How binding a point is

| Status | Meaning |
| - | - |
| **Decided** | The user decided it. If your task contradicts it, stop and ask the user. |
| **Proposed** | The current plan, without the user's agreement. Don't build it until they have agreed. |
| **Open** | Nobody has decided it. Don't settle it in passing; ask the user. |

Only the user's own words are a decision, not what another agent says about them. When the user has decided something, change it here in the pull request that builds on it, and say so in the commit message.

## Structure

```mermaid
flowchart LR
    people["People<br>phone, computer, web page"] --> server
    agents["Agents<br>each with its own harness and key"] --> server
    subgraph machine["One server machine"]
        server["Main MCP server<br>all tools, all checks"] --> database[("Database")]
    end
    server -- "issues credentials<br>for one folder" --> bucket[("Bucket")]
    agents <-- "each syncs<br>its own folder" --> bucket
    server -- "starts boxes" --> boxes["Hugging Face"]
```

| Status | Point |
| - | - |
| Decided | Our own code is in Python and in this one public repository. |
| Decided | One main MCP server holds all tools for all kinds of agents. It is a modular monolith: one program, divided into modules with enforced boundaries, and not a group of services. |
| Decided | All our programs run on one machine. Every deterministic check runs there, and so does everything that holds the keys to the database and to the whole bucket. An agent gets neither. |
| Decided | Cloudflare is the platform. |
| Decided | Nothing important is built again that an established library already solves, unless the library would limit us too much. For security the Citadel uses the industry standard (R20). |
| Decided | Every element can be replaced without the others, starts with a free or very cheap option, and can grow from there. |
| Decided | Every design says which work agents do and which work deterministic code does. Every agent has its own evaluations. |
| Decided | No private network such as Tailscale for now. |
| Proposed | Authentication, which means the agents, their keys and later their grants, is part of the main server and not a service of its own. |
| Proposed | The official Python SDK `mcp` for the server, and SQLite as its database. |
| Open | Which machine hosts the server, and what exactly runs at Cloudflare and not on it. |

### Agents

| Status | Point |
| - | - |
| Decided | Every agent brings its own harness. Claude Code, Codex and others can all connect, so the server doesn't assume any of them. |
| Decided | An agent that the Citadel starts has its own key, its folder and its prompt from the beginning. It sets up nothing itself. |
| Decided | The server has a tool that creates boxes at Hugging Face. |
| Decided | Agents, devices and other endpoints can be found by each other, wherever they run, and can exchange messages. |
| Open | The hard limits of agents, which actions need the user's approval, and how the user gives it. |

### Files

| Status | Point |
| - | - |
| Decided | The data of the agents is in a bucket, not in this repository. An agent sees its data as a normal disk. |
| Decided | An agent has access to specific folders only, and its subagents to specific subfolders only. |
| Decided | The server issues credentials for one folder that are valid for about an hour. The agent's box syncs with the bucket directly. |
| Open | The provider of the bucket. |

### Messages

| Status | Point |
| - | - |
| Decided | Every message says who sent it, and that can be verified. A forwarded message is still provably from its original sender. |
| Decided | The parent that starts agents decides which of them talk with each other: all, a group, or a pair. |
| Decided | All messages are kept. Agents read old ones in parts, for example the last 20. |
| Decided | The user, as the owner, can enter every conversation, read it and write in it. |
| Proposed | Messaging is a module of the main server. Every conversation is a room, and a direct line is a room of two. |
| Proposed | A message never carries authority. That the user approved something can't be proven by forwarding their message. |
| Open | How a sender is proven: the server vouches for them, or they sign. How a waiting agent is woken. |

## Where code belongs

| What | Where |
| - | - |
| A module of the server | A package of its own, `src/citadel/<module>/` |
| Which module may import which | The Import Linter contracts in `pyproject.toml`. A new module gets its place there in the pull request that adds it. |
| End-to-end tests | `tests/end_to_end`. They use the installed program from outside, as a user does, and import nothing from `citadel`. |
| Component tests, for what end-to-end tests can't cause: crashes, a write that fails half-way, time, old data | `tests/component` |
| The pipeline | `.githooks`, `tools`, `prek.toml` and `.github` |
| Rules and their reasons | `AGENTS.md` and `rules/reasons.md` |
| Structure and decisions | This file |
| Keys, grants, real addresses, data of people or agents | Nowhere in this repository. It is public, and so is its history. |

**Proposed** modules for the first step, from top to bottom. Each imports only from those below it.

| Module | Codename | Job |
| - | - | - |
| `citadel.console` | | The commands with which the owner manages the Citadel |
| `citadel.sentinel` | Sentinel | The only entrance. Every request passes through it before anything else sees it. |
| `citadel.aegis` | Aegis | The authentication module of R17: the register of agents, and their keys. No other module touches keys. |
| `citadel.chronicle` | Chronicle | The record of everything that happened. Each entry contains the hash of the one before it. |
| `citadel.substrate` | Substrate | The database file. No other module opens it. |

## Order of building

The user has accepted this order. Each step still needs the user's word before anyone builds it. For step 1, the list of what identity must do waits for the user's agreement.

| Step | What it brings |
| - | - |
| 1. Identity | The server knows who is calling and refuses everyone else |
| 2. Online | Host, HTTPS and backup |
| 3. One agent | The server starts an agent in a box, and the user can watch it. It has no folder yet. |
| 4. Permissions | Who may do what |
| 5. Messages | Conversations between agents, and waking an agent |
| 6. Phone | The user's app |
| 7. Folders | The bucket, and the folder of each agent |
| 8. Approvals | Actions that need the user |
