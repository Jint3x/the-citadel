# Reasons for the rules in AGENTS.md

A rule without a known reason can never be removed safely, so each has one here. The numbers continue the list of the project that this repository belongs to; its rules R1 to R9 don't concern the repository. Suggest removing a rule to the user; don't delete it yourself.

## [R10] One feature, one commit on main
- Rule: R10, 29 December 2026, asked for by Jint3x.
- Why it exists: While the Citadel was being designed, an agent wrote a complete server in one large batch outside GitHub. Nobody had reviewed it, and it was deleted. Small changes that travel one by one through the same checks can be reviewed, and a bad one can be reverted alone. One squashed commit per feature also keeps the history readable. If `main` could change in another way, the checks would mean nothing.
- When it can go: when another way of merging gives the same guarantee.

## [R11] Separate roles
- Rule: R11, 29 December 2026, asked for by Jint3x.
- Why it exists: An agent that writes the code and the tests carries the same misunderstanding into both, and then everything passes (https://arxiv.org/abs/2612.13254). The tests are therefore written by another agent, from the task, before there is any code. Some integration tests need knowledge of the code, so the builder may add those, but may not touch the others. The checker starts without history for the same reason. All it knows about the task is what the commit messages say, so the task and the reasons have to be there.
- When it can go: when tests and code no longer come from agents.

## [R12] Which tests count
- Rule: R12, 29 December 2026, asked for by Jint3x.
- Why it exists: Unit tests written by agents often repeat the code they test and are changed whenever they fail, so they prove little. End-to-end tests show what the user gets, but each one starts the whole program. For the first feature the test agent wrote 213 of them, and the user limited them to five per feature and made everything else an integration test, which replaced the component tests of before. An integration test reaches the same code without starting the program, and it can also cause what is impossible from outside, such as a crash half-way. A test that may be changed silently would lose its value. The user first wanted to check each such change personally, and then left it to the checker so that everything can merge by itself. A plan for the first feature also suggested tests to the test agent, and the user removed them: whoever gets a list tests the list, while an agent that has to work out what can go wrong finds more. In return, its tests have to be strict and complete. The five kinds came later, because the user wanted a fixed structure for the five end-to-end tests: they give the direction, and what to test within each kind is still left to the test agent.
- When it can go: the part about unit tests when the user wants them back, the rest when tests are protected in another way.

## [R13] Justify what you silence
- Rule: R13, 29 December 2026, asked for by Jint3x.
- Why it exists: The easiest way past a check is to turn it off for one line, and agents do that when they are stuck. Sometimes it is right, because tools report things that are no problem. The checker can only tell the two apart if the reason stands beside it. The next reader also learns why the exception is there.
- When it can go: when no check can be silenced.

## [R14] Pinned and three days old
- Rule: R14, 29 December 2026, asked for by Jint3x.
- Why it exists: Attackers take over packages and publish malicious versions, and most of these are found within a few days. Waiting three days avoids them, and exact pins make sure that nothing newer slips in. Security updates wait too, because a forged security update is an obvious disguise. The first proposal was seven days, and the user shortened it to three.
- When it can go: when releases are verified in a way that makes the wait unnecessary.

## [R15] Don't go around the gate
- Rule: R15, 29 December 2026, asked for by Jint3x. The list of ways around it comes from the thread that built the gate.
- Why it exists: The gate is the only thing between a secret and a public repository, and a push can't be taken back. It runs in the same container as the builder, because the user wanted a solution that works in the containers that already exist. Git lets anybody skip a hook, and a verdict is only a file, so the gate depends on agents not cheating. A found secret goes to the user because only they can tell a false alarm from a real key. Three rejections go to the user because the builder and the checker are then going in circles.
- When it can go: when the checks run somewhere that the builder can't reach.

## [R16] Nothing private
- Rule: R16, 29 December 2026, asked for by Jint3x.
- Why it exists: The user wants one public repository for everything. Whatever is pushed once is copied by others and stays in the history, even if it is deleted a minute later. The Citadel manages someone's whole digital life, so a leaked address, link or grant would point straight at it. The secret scan recognises keys but not personal details.
- When it can go: when the repository is no longer public.

## [R17] No runtime imports
- Rule: R17, 29 December 2026, asked for by Jint3x.
- Why it exists: The Citadel is one program made of modules, and only the `identity` module may touch keys and permissions. Import Linter enforces such boundaries by reading the import statements. In a trial it missed a module that was loaded through importlib. The checker therefore rejects such imports. Alembic, the established tool for changing the tables of a PostgreSQL database, can't work without loading its files that way, so the user allowed this one exception. A file that imports nothing of ours can't cross a boundary.
- When it can go: when the boundary check sees runtime imports as well.

## [R18] The user decides on tools
- Rule: R18, 29 December 2026, asked for by Jint3x.
- Why it exists: The first pipeline design arrived with about 15 tools at once, and the user stopped it. Each tool was then discussed and decided on its own. This file is what every new agent learns the decisions from, so it has to stay true. Version numbers were left out because they would be outdated after the first update. The libraries of the Citadel itself are different: the user left their choice to the agents, as long as they follow R20.
- When it can go: when the user hands these decisions over.

## [R19] Build what was asked, on what was decided
- Rule: R19, 29 December 2026, suggested by the project that this repository belongs to.
- Why it exists: An agent once read a remark about the design as an order to build it, and wrote a whole server that the user hadn't asked for. Agents also tend to settle open questions in passing, and then code stands on a choice that nobody made. The user wants to take one step at a time and decide on each. An agent that knows only its clone can't see those conversations, so the repository itself has to say what is decided.
- When it can go: when the architecture is built and its decisions show in the code.

## [R20] Use what is proven
- Rule: R20, 29 December 2026, asked for by Jint3x.
- Why it exists: While the identity of the agents was being planned, the user saw that each part could either use an established standard or be invented anew, and asked for this rule to be very clear. Security code that someone writes themselves usually looks right and passes its own tests, and fails only when it is attacked. The user then widened the rule to everything important: a library that a major company or a known project maintains has been tested by many others, so there is less to check for bugs here. Agents write their own versions quickly and with confidence, and each one would have to be maintained. The exception came right after: a library that fits badly costs more than a small function of our own. It leaves out cryptography, where a mistake stays invisible until someone uses it.
- When it can go: never for security. For other parts, when the user decides so.

## [R21] An AGENTS.md for every folder with specifics
- Rule: R21, 29 December 2026, asked for by Jint3x.
- Why it exists: Each agent starts without any memory of the project and often changes only one part of it. One file for everything would grow until nobody finds anything in it, and what is special about a folder would be known only to the agent that built it. The user wants anyone who works in a folder to understand its connections and why something is there. Claude Code loads a file in a subfolder only if it is called `CLAUDE.md`, as long as the root has one too, and Codex loads only those between the root and the folder it was started in (documentation of both, 29 December 2026). Hence the second file, and the sentence that one has to read it.
- When it can go: the `CLAUDE.md` beside it when Claude Code loads `AGENTS.md` in subfolders in any case.
