# Working on rAIndeer with Claude Code

How the repository, the agent sessions and the developers work together.
Keep this file current!

## The core idea

The repository is the project's memory. Agent sessions are short and forget everything when they
end, so everything that must survive a session lives in files:

- **Specs** say what we're building (`docs/product-concept.md`, `docs/implementation-plan.md`).
- **ADRs** say what we decided and why (`docs/adr/`).
- **Task files** say what "done" means for each piece of work (`docs/tasks/phase-N.md`).
- **`STATUS.md`** says where we are right now and what comes next.
- **Git history** says what actually happened.

Every session follows the same loop: read the state, do one task, verify, write the state back, commit.
Anyone (a new session, another model, another developer) can continue from the last commit.

---

## 1. Files and what they do

### Instructions for the agent

| File | What it does | Loaded |
| --- | --- | --- |
| `CLAUDE.md` | Claude Code's entry point: where things are, the session protocol, what not to do, git conventions, which skills and subagents exist. Imports `AGENTS.md`. | Automatically, every session |
| `AGENTS.md` | Tool-neutral project rules: the 8 non-negotiable rules (engines compute, all writes via commands, propose semantics, role aliases only, no real personal data…), workflow and coding conventions. Other coding agents read it too. | Via `CLAUDE.md` |
| `CLAUDE.local.md` (not committed) | Your personal instructions for this repository, e.g. "explain in more detail". | Automatically, only on your machine |

### Project state

| File | What it does |
| --- | --- |
| `STATUS.md` | Current phase, next task, owner actions, decisions needed, items needing owner review, parked ideas, session log. The handoff note between sessions. |
| `docs/tasks/README.md` | Format and rules for task files, and the model legend. |
| `docs/tasks/phase-N.md` | Session-sized tasks for one phase: what to build, files, dependencies, checkable "Done when" criteria, suggested model, and Notes for deviations. |

### Specs and decisions

| File | What it does |
| --- | --- |
| `docs/product-concept.md` | Exported concept doc: product, user flow, object model, feasibility, data sources. |
| `docs/implementation-plan.md` | Exported plan: architecture, stack, model roles, data model, commands, phases. |
| `docs/adr/0000-template.md` | Template for new decisions. |
| `docs/adr/0001`–`0006` | Accepted decisions from the concept phase: ADR process, FastAPI + command layer, custom Next.js frontend, LiteLLM role aliases, Postgres as single store, engines compute / models explain. |
| `docs/catalog/README.md` | Where document, scenario and draft type specs go (filled phase by phase). |
| `docs/design/prototype/` | The ten prototype screens plus a guide on reading them. Visual reference for phase 8. |

### Owner and environment

| File | What it does |
| --- | --- |
| `docs/owner-checklist.md` | Manual steps only people can do: installs, models on ollama, secrets, test data, decisions. Ticked so agents know what's available. |
| `docs/local-environment.md` | Hosts, ports and model tags. No secrets. Agents read it from task 0.3 and phase 2 on. |
| `README.md` | Short project overview and documentation map; quick start is added in task 0.7. |
| `.gitignore` | Keeps `.env`, secrets, real documents (`evals/private/`), personal Claude files and build output out of git. |

### Claude Code configuration (`.claude/`)

| File | What it does |
| --- | --- |
| `settings.json` | Permissions: routine git, `just`, `uv run` and `pnpm` checks run without asking; pushes, merges, dependency installs and `docker compose up/down` ask first; reading `.env` and force-pushing are denied. Also registers the two hooks. |
| `settings.local.json` (not committed) | Your personal permission tweaks. |
| `skills/start-session/` | `/start-session [task]`: loads `STATUS.md` and git state, reads the task, checks prerequisites, proposes a plan and waits for approval. |
| `skills/end-session/` | `/end-session`: runs checks, gets an independent review, ticks criteria with evidence, updates the task file and `STATUS.md`, commits. |
| `skills/review/` | `/review`: runs the reviewer subagent on the branch's changes in a separate context. |
| `skills/plan-phase/` | `/plan-phase N`: planning session on Opus (high effort). Checks specs for gaps, writes `docs/tasks/phase-N.md`, proposes ADRs. No application code. |
| `agents/reviewer.md` | Read-only reviewer on Opus: AGENTS.md rules, acceptance criteria, correctness, tests, security, scope. |
| `agents/test-runner.md` | Runs checks on Haiku and summarises failures. Doesn't fix anything. |
| `agents/eval-runner.md` | Runs eval suites on Sonnet and reports regressions against the baseline. |
| `hooks/session-start.sh` | Prints the top of `STATUS.md`, the branch and uncommitted changes at the start of every session. |
| `hooks/format.sh` | Formats Python (Ruff) and frontend files (Prettier) after every edit, once those tools exist. |

---

## 2. Commands by stage

### Built-in Claude Code commands you'll use

| Command | Use it for |
| --- | --- |
| `/model <opus\|sonnet\|haiku\|opusplan\|fable>` | Switch model for the session. |
| `/effort <low\|medium\|high\|xhigh\|max>` | Set reasoning effort. |
| `/clear` | Start fresh between tasks. Prefer this over long sessions that keep compacting. |
| `claude --continue` | Reopen the last session, e.g. after hitting a usage limit mid-task. |
| `claude --resume` | Pick an earlier session to reopen. |
| Plan mode (Shift+Tab) | Make the agent plan without editing files. |

### Project workflow

| Stage | Command | Model | What happens |
| --- | --- | --- | --- |
| **Before a phase** | `/plan-phase N` | Opus, high (set by the skill) | Gap check, questions for you, `phase-N.md`, proposed ADRs, `STATUS.md` updated, commit. |
| **Start a task** | `/clear`, then `/start-session` (or `/start-session 1.4`) | As suggested in the task: usually `opusplan` or Sonnet medium; Opus high for design-heavy tasks | Plan proposed; you approve or adjust. |
| **During the task** | Normal conversation | Same as in session | Tests first for domain, engines, commands; implementation; checks. |
| **Mid-way check** | `/review` | Reviewer on Opus | Optional independent review before continuing. |
| **End the task** | `/end-session` | Same as in session | Checks, review, criteria with evidence, task file and `STATUS.md` updated, commit. |
| **Limit hit mid-task** | Let it commit `wip:` if possible; later `claude --continue` or `/start-session` | Any | The next session reads the `wip:` state and the Notes. |
| **After the task** | You (or a colleague) review the commit or pull request | — | Answer "Decisions needed", sign off "Needs owner review", merge. |
| **End of a phase** | `/review` on the whole phase branch, optionally with `/model fable` | Opus or Fable | Cross-cutting review before merging into `main`. |

---

## 3. What stays up to date, and who updates it

Nothing updates itself between sessions. "The agent updates" means: **the agent updates it when one of
the skills runs**. If you work without the skills, you (or your prompt) must do these updates.

### Updated by the agent as part of the workflow

| What | When | By which skill |
| --- | --- | --- |
| `STATUS.md`: next task, blockers, decisions needed, needs owner review, session log | Every session end | `/end-session` |
| Task checkboxes, status and Notes in `phase-N.md` | Every session end | `/end-session` |
| Commits with `Task: N.M` | Every session end | `/end-session` |
| New `phase-N.md` | Before each phase | `/plan-phase` |
| ADRs with status "Proposed" | When a phase or task needs a decision | `/plan-phase`, or during a task |
| Catalog specs (`docs/catalog/*.yaml`) | When the phase that needs them is planned or built | `/plan-phase` or the task |
| README quick start, port list in `local-environment.md` | Phase 0 | Task 0.7 |

### Initiated by developers

| What | When | Who |
| --- | --- | --- |
| Accept or reject proposed ADRs (change the status line) | During pull request review | Owner or tech lead |
| Answer "Decisions needed" in `STATUS.md` | As soon as they appear | Owner |
| Sign off "Needs owner review" items (legal rules, benefit parameters, deadline rules) | Before the code relying on them merges | Owner, later a lawyer |
| Tick `docs/owner-checklist.md` | When you've done a manual step | Whoever did it |
| Fill in `docs/local-environment.md` | Before task 0.3 and phase 2; when models change | Owner |
| Change the specs (`product-concept.md`, `implementation-plan.md`) | When the product or architecture changes; ask the agent to draft, you review | Owner |
| Change `CLAUDE.md`, `AGENTS.md`, skills, subagents | When the agent keeps making the same mistake, or the workflow changes | Any developer, via pull request |
| Change `.claude/settings.json` permissions | When prompts become annoying or something should be blocked | Any developer, via pull request |
| Update the prototype in `docs/design/prototype/` | When the design changes on the canvas | Whoever changed the design |
| Move items from "Later / parked" into a phase | At the next `/plan-phase` | Owner |

A useful habit: whenever you correct the agent twice for the same thing, add one line to `CLAUDE.md`
or `AGENTS.md` so the next session doesn't need the correction.

---

## 4. Several developers on one repository

### Rules for working in parallel

1. **One task, one person, one branch.** Branch per task: `phase-N/<task-id>-<slug>`, e.g.
   `phase-1/1.4-command-framework`. (The single-developer convention in `CLAUDE.md` is one branch
   per phase; switch to per-task branches as soon as a second person works in parallel.)
2. **Claim before you start.** Set the task's status line to `in progress (@name, branch …)` and
   push that one-line change to `main` straight away, so nobody else starts the same task.
3. **Check for overlap.** Before starting, compare the "Files:" line of your task with tasks already
   in progress. If they touch the same files, don't run them in parallel.
4. **Contracts before parallel work.** Tracks such as the corpus, the deadline engine and the
   frontend can run in parallel only once the shared interfaces are merged: domain models, command
   schemas, the OpenAPI spec. Before that, parallel sessions invent incompatible versions of the same thing.
5. **Separate worktrees for parallel sessions on one machine.** `git worktree add ../raindeer-1.4 phase-1/1.4-command-framework`,
   then one Claude Code session per worktree.

### Avoiding conflicts in the shared state files

`STATUS.md` is the file most likely to conflict, because every session edits it. With more than one
developer:

- **On task branches**, the agent writes progress into **its own task's section** in `phase-N.md`
  (status, ticked criteria, Notes) and puts the session log in the **commit message or pull request
  description**. It doesn't edit `STATUS.md`.
- **On `main`**, `STATUS.md` is updated **after each merge** by whoever merges: next tasks, decisions
  needed, owner review items, one log line per merged task.
- If a phase has several independent tracks, use `status/<track>.md` per track and keep `STATUS.md` as a short index.

The `/end-session` skill currently updates `STATUS.md` directly, which is right for one developer.
Adjust it (one paragraph) before the other developers join.

### When work can be handed over cleanly

| State | Can someone else pick it up? | What's required |
| --- | --- | --- |
| Task done and merged | Yes, fully | Nothing extra; the next person runs `/start-session`. |
| Task done, pull request open | Yes | Review comments go into the pull request; the next session reads them. |
| Mid-task, `wip:` commit pushed | Yes, with a handoff note | See the checklist below. |
| Mid-task, uncommitted local changes | No | Commit as `wip:` and push first, or finish. |
| Mid-task on a branch that depends on something unmerged | Risky | Merge or rebase the dependency first, or hand over both together. |

**Handoff checklist for an unfinished task** (ask the agent: "prepare a handoff"):

- [ ] Everything committed as `wip: …` and pushed.
- [ ] The task's Notes say: what's done, what remains (as a list), what's known to fail and why, decisions taken so far.
- [ ] Status line says `in progress — handed off to @name` (or `open for pickup`).
- [ ] No setup exists only on your machine: new environment variables are in `.env.example`, new services in Compose, new manual steps in `owner-checklist.md`.

**Picking up:** `git fetch && git switch <branch>`, then `claude` and `/start-session N.M`. The skill
explains the `wip:` state before planning anything new.

### Personal versus shared settings

| Shared (committed) | Personal (not committed) |
| --- | --- |
| `CLAUDE.md`, `AGENTS.md` | `CLAUDE.local.md` |
| `.claude/settings.json` | `.claude/settings.local.json` |
| `docs/local-environment.md` as a **template** | Your real hosts and model tags in `docs/local-environment.local.md` (add it to `.gitignore`) |
| `.env.example` | `.env` |

As soon as developers have different machines or model servers, keep only placeholders in
`docs/local-environment.md` and put real values in the `.local` variant. Tell agents to prefer the
`.local` file when it exists (one line in `CLAUDE.md`).

---

## 5. Keeping the docs from going stale

Stale docs are worse than missing docs: agents believe them. These rules keep them honest.

1. **One home per fact.** The spec says what we intend; an ADR says what we decided; the task file says
   what's done; the code says what's true. Link between them instead of copying details.
2. **Deviations are written down in the same pull request.** If the implementation differs from the
   plan, the pull request also updates the task's Notes, adds an ADR if it's architectural, and edits
   the spec if future work depends on it. Reviewers check this like they check code.
3. **Specs live in the repository now.** The Claude Docs were the starting point; `docs/*.md` in git is
   the source of truth. If you change a Claude Doc, re-export it and commit the result as its own
   change, or better, stop editing the Claude Docs.
4. **Every phase starts with a reconciliation.** `/plan-phase N` compares specs, ADRs and task Notes with
   the code and flags drift. Don't skip it, even when the next phase seems obvious.
5. **Every phase ends with a sweep** (ask the agent, 15 minutes): empty "Needs owner review" and
   "Decisions needed", sort "Later / parked", mark superseded ADRs, update the README quick start.
6. **Watch the dates.** `STATUS.md` has a "Last updated" line. If it's older than the latest merge
   into `main`, it's stale; fix it before starting new work.
7. **Keep `CLAUDE.md` short.** Under about 200 lines. Long instruction files get followed less reliably.
   Move details into the docs they belong to and link them.

### Things to avoid

- Editing `STATUS.md` on several branches at once.
- Leaving work only on your machine, or in an unpushed branch, when you stop.
- Letting an agent "just quickly" start the next task in the same session.
- Merging code whose "Needs owner review" items aren't signed off.
- Recording decisions only in chat, in pull request comments, or in someone's head.
- Committing real documents, real identity codes, or `.env`.
- Copying spec text into task files. Link to it instead, so there's only one place to update.

---

## Quick reference

```text
New phase:      /plan-phase N            (Opus, set by the skill)
Each task:      /clear → /start-session → approve plan → build → /end-session
Review:         /review                  (any time; always at phase end)
Limit hit:      wip commit → later: claude --continue  or  /start-session
Hand over:      "prepare a handoff" → push → colleague: git switch <branch> → /start-session N.M
After merge:    update STATUS.md on main (multi-developer setup)
```
