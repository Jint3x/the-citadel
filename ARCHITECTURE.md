# Architecture of The Citadel

Read this before you plan a feature or decide where code goes. It holds the structure, the decisions behind it and the order of building. How a change gets into `main` is in [AGENTS.md](AGENTS.md).

The Citadel is one flexible and secure system for a whole digital life. People and agents connect to it from any phone, computer, container or web page, and each of them reaches only what they have permission for. Agents do the work, and deterministic code does the checks.

The **Overseer** is the one person who runs the Citadel, and its only administrator. That is the person these documents call the user.

**Built so far:** a server that refuses every request, because no key exists yet, and its database. It consists of the modules `cli`, `gateway` and `database`.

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
| Decided | The Citadel is flexible: everybody who runs one can give it a structure of their own. Agents and their hierarchy, roles, and later projects and tags are data of that installation. Nothing of one person's setup is written into the code. |
| Decided | Every design says which work agents do and which work deterministic code does. Every agent has its own evaluations. |
| Decided | No private network such as Tailscale for now. |
| Decided | Identity and permissions are part of the main server and not a service of their own. |
| Decided | The server is built with the official Python SDK `mcp`, and its database is PostgreSQL. |
| Decided | Where the server is hosted and how requests reach it. The answer is not in this public repository; ask the user if your task depends on it. |
| Open | What Cloudflare is used for. |

### Identity and permissions

This is what the first step has to do. The user has agreed to every point.

| Status | Point |
| - | - |
| Decided | Every request needs a key. Without a valid one the server refuses everything, even the list of its tools. |
| Decided | Every agent is one entry in a register, with a permanent ID, a unique name, a type and a parent. An ID is never used again. |
| Decided | The server takes the identity from the key and ignores what the agent claims to be. |
| Decided | A key is 256 random bits. It is shown once, to whoever created it, and stored only as a hash. A lost key can be replaced; the old one stops working at once. |
| Decided | Every action has its own permission and is refused without it. At first only the Overseer may do anything. The exception is `whoami`, which tells callers only about themselves. |
| Decided | A role is a named set of permissions, and an agent can have several. Only the Overseer creates, changes, deletes, gives and takes roles. A change counts from the next request on. |
| Decided | With the permission for it, an agent can create agents, list them and pass on single permissions. It does so only to its own descendants, and passes on only what it holds itself. If it loses a permission, everyone who got it from there loses it too. |
| Decided | For now, only the Overseer replaces keys and cuts agents off. No agent gets a permission or a tool for it. |
| Decided | Cutting an agent off is final, works from the next request on and includes all its descendants. |
| Decided | Every accepted request and every change is an entry in a record whose entries are chained by their hashes. If the entry can't be written, nothing is carried out. Refused requests are counted, so that strangers can't fill the disk. A key never appears in the record. |
| Decided | The Overseer can watch the record live. |

### Agents

| Status | Point |
| - | - |
| Decided | Every agent brings its own harness. Claude Code, Codex and others can all connect, so the server doesn't assume any of them. |
| Decided | An agent that the Citadel starts has its own key, its folder and its prompt from the beginning. It sets up nothing itself. |
| Decided | The server has a tool that creates boxes at Hugging Face. |
| Decided | Agents, devices and other endpoints can be found by each other, wherever they run, and can exchange messages. |
| Decided | Later, when the server starts agents, an agent can stop those below it. |
| Proposed | Stopping an agent ends its run and leaves it its key. |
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
| Decided | The Overseer can enter every conversation, read it and write in it. |
| Proposed | Messaging is a module of the main server. Every conversation is a room, and a direct line is a room of two. |
| Proposed | A message never carries authority. That the user approved something can't be proven by forwarding their message. |
| Open | How a sender is proven: the server vouches for them, or they sign. How a waiting agent is woken. |

## Where code belongs

| What | Where |
| - | - |
| A module of the server | A package of its own, `src/citadel/<module>/` |
| Which module may import which | The Import Linter contracts in `pyproject.toml`. A new module gets its place there in the pull request that adds it. |
| End-to-end tests | `tests/end_to_end`. They use the installed program from outside, as a user does, and import nothing from `citadel`. |
| Integration tests | `tests/integration`. They import our modules and run several of them together with the real test database, without starting the whole server as a program. |
| The pipeline | `.githooks`, `tools`, `prek.toml` and `.github` |
| Rules and their reasons | `AGENTS.md` and `rules/reasons.md` |
| Structure and decisions | This file |
| Keys, grants, real addresses, data of people or agents | Nowhere in this repository. It is public, and so is its history. |

**Decided:** the modules of the first step, from top to bottom. Each imports only from those below it, so `gateway` can ask `identity` whether a key is valid, but never reads the table of keys itself.

| Module | What it contains |
| - | - |
| `citadel.cli` | The Overseer's commands: start the server, prepare the database, create, list and cut off agents, replace keys, manage permissions and roles, read and check the audit log |
| `citadel.gateway` | The MCP server and its tools. It checks every request for a valid key, refuses requests that are too large, has each accepted request recorded before it runs, and counts the refused ones. |
| `citadel.identity` | The register of agents, the hashed keys, permissions and roles, and the one place that decides who may do what |
| `citadel.audit_log` | The record: add an entry, read entries, check that nothing was changed |
| `citadel.database` | The connection to PostgreSQL, and creating or updating its tables |

## Order of building

The user has accepted this order and released step 1. Every later step still needs the user's word before anyone builds it.

| Step | What it brings |
| - | - |
| 1. Identity | The server knows who is calling and what the caller may do, and refuses everything else |
| 2. Online | Host, HTTPS and backup |
| 3. One agent | The server starts an agent in a box, and the user can watch it. It has no folder yet. |
| 4. Permissions | Built together with step 1. Every later tool brings its own permission. |
| 5. Messages | Conversations between agents, and waking an agent |
| 6. Phone | The user's app |
| 7. Folders | The bucket, and the folder of each agent |
| 8. Approvals | Actions that need the user |
