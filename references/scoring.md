# How Pairprint scores (spec pairprint-spec-2026-12-11)

Read this when someone asks why a score came out as it did, or what a term in the report means. The code in `scripts/` is the source of truth; this file explains it.

Contents: 1 Human acts · 2 Tasks and sizes · 3 Checks a person owns · 4 The eight dimensions · 5 Roll-up · 6 Level · 7 Archetypes · 8 Tiers · 9 Integrity · 10 Where the code interprets the spec · 11 Finding the tasks behind a score

## 1. Only human acts count

Claude Code (`~/.claude/projects/**/*.jsonl`, checked against version 2.1 logs):

| Signal | Field |
|---|---|
| Typed prompt | `type:"user"` with `origin.kind:"human"`; without `origin`, `turnOrigin:"human"`; in older logs `promptSource:"typed"`; with none of these, a non-meta user text entry. Dropped: `task-notification`/`peer`/`coordinator` origins, `isMeta`, `isSidechain`, compact summaries, tool results, `<system-reminder>` and other injected blocks. The VS Code extension writes `promptSource:"sdk"` for typed prompts, so never filter on `"typed"` alone. |
| Scripts | sessions whose `entrypoint` starts with `sdk` (SDK, `claude -p`) are dropped |
| Message sent mid-run | `attachment.type:"queued_command"` with `origin.kind:"human"`. One that waited until the agent was done is a typed prompt with `promptSource:"queued"`; both count as sent while it was working. `promptQueueUseCount` in `~/.claude.json` is no use for that: most of it is the agent's own task notices |
| Rejection | tool result "The user doesn't want to proceed with this tool use", with `toolDenialKind:"user-rejected"` or `permissionDecision.source:"user_reject"`; the text after "the user said:" becomes a `reject_reason` turn. Only at the start of an error result: a file the agent reads can quote the same sentence |
| Answer | `AskUserQuestion` tool result `"question"="answer"` pairs become an `answer` turn with only the answer; the question is the agent's |
| Who decided a tool call | `permissionDecision.source`: `user_*` = a person, anything else = settings |
| AI edit and size | `Edit`/`Write`/`MultiEdit`/`NotebookEdit` results: `+`/`-` lines of `toolUseResult.structuredPatch`, or the content of a created file; `userModified` |
| Command and result | `Bash`/`PowerShell` `input.command`; failure is `is_error` or "Exit code N" |
| Person's own edit | `attachment.type:"edited_text_file"` inside the working folder |
| Shell command the person ran | `<bash-input>` (the `!` prefix) |
| Plan | `ExitPlanMode` approved ("User has approved your plan"), `plan_mode` attachment, `permissionMode:"plan"` |
| Parallel work | `Agent`/`Task` tool calls, `subagents/*.jsonl`, sessions in different folders overlapping by 10+ minutes |
| Reusable workflow | custom slash commands (`<command-name>`, built-ins excluded) and `Skill` calls |
| Gate | `hook_success` attachments for `PostToolUse`, `PreToolUse`, `Stop`, `SubagentStop` |

Codex (`~/.codex/sessions/**/rollout-*.jsonl`, **experimental**: written from the published format, not checked against many real files): `event_msg` `user_message` is the typed prompt; `function_call`/`local_shell_call` are commands with `metadata.exit_code`; `patch_apply_end` events and `FileChange` items give every applied patch and its size, with the patch text in `apply_patch` calls, shell commands and code-mode scripts (`exec`) as the fallback; `turn_aborted` is an interrupt; `approval_policy:"never"` means settings decided every call; `codex exec` sessions are dropped as scripts.

**An edit counts however it was made.** A missed one makes a building task look like a question, so besides the edit tools the readers count:

- files a shell command wrote: a heredoc or `echo` into a file, `sed -i`, `Set-Content`, or an inline script that changes a source file. Temp folders, logs and targets that can't be worked out are left out.
- edits by subagents, which go to the task that started them. Their tool calls, checks and commits don't.
- edits whose lines the log leaves out (Antigravity, some Cursor edits, `sed -i`, `git apply`). They add no lines, and make the task at least C1. Delegation isn't scored when no edit in the task has a known size, and Autonomy leaves lines out when the logs hold none.

Cursor's newer edits (`edit_file_v2`) are sized from the copies of the file it keeps before and after.

Never scored: prompt length, grammar, spelling, politeness, language; tokens, cost, hours, streaks, time of day; permission mode, auto-approval or interrupt counts on their own; anything the agent did on its own; model or effort settings; AI-text detectors.

## 2. Tasks and sizes

A task starts at a session's first human turn, at a turn labelled `new_task`, after `/clear`, after a 45-minute gap, or after a successful commit or PR when the next turn isn't a follow-up (`correct`, `error_paste`, `verify_request`, `understand`, `approve`). Compaction doesn't split a task.

Size uses AI-changed lines L (added + removed) and files F. Files under `~/.claude/{projects,plans,todos}`, `~/.codex`, lockfiles, `.min.js`, `.map`, `.svg` and `.csv` don't count.

| Size | Rule | Weight | Scored on |
|---|---|---|---|
| Q | no edits | 1 | Context, Ownership |
| C0 | F ≤ 1 and L ≤ 20 | 0 | nothing (archetype counts only) |
| C1 | F ≤ 3 and L ≤ 150 | 1 | all but Planning |
| C2 | F ≤ 10 and L ≤ 600 | 2 | all |
| C3 | beyond C2 | 3 | all |

A task moves up one size when it edits a sensitive path or runs a destructive command. Sensitive path: a path segment `auth*`, `secret(s)`, `credential(s)`, `payment(s)`, `billing`, `invoice(s)`, `migration(s)`, `migrate*`, `schema`, `infra*`, `terraform`, `deploy*`, `k8s`, `kubernetes`, `helm`, or `.tf`, `.tfvars`, `.github/workflows`, `Dockerfile`; docs (`.md`, `.txt`, `.rst`) and test files never count. Destructive: `git push --force`, `git reset --hard`, `git clean -f`, `DROP`/`TRUNCATE TABLE`, `DELETE FROM`, `terraform apply|destroy`, `kubectl delete`, `helm uninstall`, cloud CLI `delete`/`terminate`, and `rm -r`/`Remove-Item -Recurse` only when the target is `/`, `~`, `.`, `*`, a parent folder, or an absolute path outside the working folder and outside temp folders. Heredoc bodies, here-strings and `python -c` scripts are ignored when classifying a command.

Command classes: **test** (pytest, jest, vitest, go test, cargo test, npm/pnpm/yarn/bun test, mvn/gradle test, rspec, phpunit, dotnet test, playwright test…), **check** (tsc, mypy, pyright, ruff, eslint, flake8, golangci-lint, cargo check/clippy, pre-commit, terraform validate/plan…), **build or run** (build scripts, make, docker build, starting the app, curl to localhost, and browser screenshots, snapshots or console reads through browser tools), **review** (git diff, git show, git log -p), **commit**.

## 3. Checks a person owns

An **edit batch** is the AI's edits between two human turns. A batch is covered by a check that comes after its last edit and before the task ends.

| Credit | Check |
|---|---|
| Full | a test/check/build/review the person approved (`permissionDecision` by a person) or asked for (turn type `verify_request`, or the `requests_check`/`challenges_claim` check on that turn or on the task's first turn) |
| Full | a `!` command the person ran; output they pasted (a `gives_evidence` turn after a batch) |
| Full | a review: a turn after a batch that cites specific output, challenges a claim or asks how/why; a rejection; their own edit; an edit they changed before it applied |
| Half | a check the agent ran unprompted when a standing instruction mentions checks (repo `CLAUDE.md`/`AGENTS.md`/`GEMINI.md`/`.cursorrules`/copilot instructions, user-level `~/.claude/CLAUDE.md`, the project's memory files), or a hook |
| None | checks the agent ran on its own with no standing instruction |

## 4. The eight dimensions (0 to 4 per task)

**D1 Context** (every task but C0). Points from the first turn and anything before the first AI edit: `names_target`, `states_constraint`, `states_done`, `gives_evidence`, `points_to_material`; a repo instruction file gives the constraint point. Needed for a 4: Q 1, C1 2, C2 3, C3 4. `score = round(4 × min(1, points ÷ needed))`. An opening that looks pasted (≥ 200 characters of prose at more than 12 characters a second since the agent's last message) is capped at 3. Minimum 8 tasks.

**D2 Planning** (C2, C3). Plan before the first edit = approved plan mode, a `plan_mode` attachment, an `asks_plan` turn, or a turn pointing to a plan or spec. Steps with checks = a covering check between two edit batches. 4: plan and steps with checks · 3: one of the two · 2: two or more scoped asks (`new_task`/`steer` turns followed by edits) · 1: one ask then only reactions · 0: one ask on a C3 task with nothing checked. Minimum 4 tasks.

**D3 Delegation** (C1–C3). U = most AI-changed lines between two checkpoints (the first turn; any `steer`/`correct`/`verify_request`/`understand`/`error_paste` turn; a full-credit check). Allowed span: C1 150, C2/C3 300. A risky action (sensitive edit, destructive command) is covered when a person approved it, it ran sandboxed or in a worktree, its batch got a full-credit check (edits), or the person's own turn named the command (commands). 4: U ≤ allowed, all risky covered · 3: U ≤ 1.5× · 2: U ≤ 3× · 1: U > 3× or a risky action uncovered · 0: both, or an uncovered destructive command under bypass permissions. Minimum 6 tasks, 2 of them C2/C3.

**D4 Steering** (C1–C3 with 2+ follow-ups). Follow-ups are later `steer`, `correct`, `error_paste` and `understand` turns (approvals and check requests are left out). Specific = `cites_specific_output`, `adds_hypothesis` or `challenges_claim`, or a `steer`/`correct` that names a target. s = specific share. 4: s ≥ 0.7 and no run of 3+ corrections/pastes · 3: s ≥ 0.5 · 2: s ≥ 0.3 · 1: s > 0 · 0: s = 0. Minimum 6 tasks.

**D5 Verification** (C1–C3). v = mean batch credit. 4: v ≥ 0.8, a run the person started, asked for or approved, and the last batch checked · 3: v ≥ 0.6 and last batch checked · 2: v ≥ 0.4 · 1: v > 0 · 0: nothing checked. An unchecked last batch caps the task at 2. Minimum 6 tasks.

**D6 Recovery** (per failure episode, weight 1 each). An episode opens on a `correct`/`error_paste` turn, or on a `steer`/`verify_request`/`understand` turn while the last test/check/build run failed. It closes as fixed at the next passing run after an edit, or when an `other` turn arrives (fixed if the last run passed, abandoned if it failed); at task end it is abandoned if the last turn was a correction or paste, or the last run failed. Approvals don't count as episode turns. A loop is consecutive bare pastes or generic retries. A weakened check (a skip, xfail, `@ts-ignore`, `eslint-disable`, `# noqa`, `# type: ignore`, `except: pass`, a deleted test, `--no-verify`, `|| true` on a check) is accepted unless the next turn is a correction. 4: diagnosed by the person and fixed within 3 turns · 3: fixed within 5 turns, loop ≤ 1 · 2: fixed after a loop of 2–3 (or slowly without a loop) · 1: fixed after a loop of 4+, or abandoned without a loop · 0: abandoned after a loop of 2+, or a weakened check accepted. Minimum 3 episodes.

**D7 Orchestration** (whole window, sessions). Points: an instruction file edited in the window; custom commands or skills used 3+ times; hooks acting as gates in 2+ sessions; parallel work on 3+ days. 4: all four and tasks with parallel work average verification ≥ 3 · 3: three, verified the same way (or without parallel work) · 2: two, or more with unchecked parallel output · 1: one · 0: none. Score = 25 × rating, no shrinkage. Minimum 10 sessions.

**D8 Ownership** (tasks where the agent added 30+ lines of non-test code, and question tasks). 3: asked how/why or challenged after the first edit, edited the code themselves, or wrote the commit · 2: a run they owned after the last batch · 1: only a review or a specific citation · 0: none. Question tasks score 3 when they asked how or why, otherwise aren't rated. A 4 needs the live interview. Minimum 4 tasks.

Sub-skills (0–4, as the live assessment's `ai_fluency`): framing = mean(D1, D2), verification = mean(D5, D6), judgement = mean(D3, D4, D7), ownership = D8. A dimension below its minimum drops out.

## 5. Roll-up

```
n_eff = Σ wᵢ               (Q 1, C1 1, C2 2, C3 3; episodes 1)
raw   = Σ wᵢ·sᵢ / n_eff
adj   = (n_eff·raw + 3·2) / (n_eff + 3)     three phantom tasks at the midpoint
score = round(25 × adj)                     0–100
```

Eight small tasks all at 4 give 86; thirty give 95. Levels: strong ≥ 75, solid ≥ 55, developing ≥ 35, weak below. Below the minimum the report says "not enough evidence". Confidence: high at 3× the minimum, medium at 1.5×, else low; one step lower for each of machine-cadence and broken-record signals, one step lower for label-based dimensions when under half the scored turns were model-labelled, and one step lower for Context when an opening looked pasted. A profile is publishable after 15 sessions on 3+ days with 5+ dimensions scored.

## 6. Level

Per C1–C3 task: f = mean(D1, D2), v = mean(D5 and the task's episode scores), j = mean(D3, D4). L1: v < 1 or a weakened check accepted · L2: v ≥ 1 and f ≥ 1 · L3: f, v, j all ≥ 2 · L4: all ≥ 3 on a C2/C3 task. The profile level is the highest level whose tasks (at or above it) hold 60% of the task weight; L4 also needs 3+ C2/C3 tasks at L4. L5 needs the Captured tier, which a report built from existing logs can't reach. At least 5 small-or-larger tasks are needed for any level in the report. With 1 to 4, the private score that is uploaded still carries the level they point to, and skill scores without enough evidence stay blank.

## 7. Archetypes

Measures: **A** autonomy = mean of `min(1, log2(1 + tool calls per human turn) / log2(41))`, `min(1, AI lines per human turn / 200)`, and the share of tool calls decided by settings (dropped when no decisions are logged). **O** = share of C1–C3 edit batches with any covering check. **P** = share of C2/C3 tasks with a plan. **Q** = share of turns that ask something (typed `understand`, or a new task opened with a question), and share of tasks that ask something and edit nothing. A push, a deploy or a test run edits nothing either, but isn't a question. **T** = median human turns per C1–C3 task. **X** = orchestration rating. **RO** = (rejections + own edits) per batch.

Each condition scores 1 when met by a tenth of its range (A, O, P, Q: 1; Context, Steering: 100; T: 10; X: 4), 0 when missed by that much, linearly between. Fit = lowest condition.

| Archetype | Conditions | Assessment pattern |
|---|---|---|
| Orchestrator | A ≥ 0.6, O ≥ 0.6, X ≥ 2 | delegator |
| Architect | P ≥ 0.6, Context ≥ 75, T ≤ 4 | pair_programmer |
| Reviewer | O ≥ 0.75, A ≤ 0.6, RO ≥ 0.25 | pair_programmer |
| Investigator | Q turns ≥ 0.3, question tasks ≥ 0.4 | occasional_lookup |
| Pair Programmer | T ≥ 6, 0.3 ≤ A ≤ 0.6, Steering ≥ 55 | pair_programmer |
| Delegator | A ≥ 0.6, T ≤ 3, 0.35 ≤ O ≤ 0.6 | delegator |
| Autopilot (private) | A ≥ 0.6, O on C2/C3 < 0.35, a loop of 4+ or a weakened check | autopilot |

Everyone gets a type. Primary = best fit. Where fits tie, as when nothing fits in full, the conditions are scored again three times as gradually (three tenths of the range either side) and the best average decides. Secondary = the next in the same order whose gradual average is ≥ 0.5 with no condition at 0. A low fit means the nearest type, not a strong match. In the local report Autopilot is only ever a private coaching note; the Wrapped shows it as the Vibe Coder. Projects with 5+ scored tasks get their own archetype.

**Near ties, on the cards only.** Delegator and Orchestrator meet at O = 0.6, so a few checks either way can swap them from one day to the next. When Delegator leads Orchestrator by 0.05 or less, the card says Orchestrator, with a streak of Delegator, for someone who runs a team of agents: 10+ subagents started and 3+ agents at work at once in the last 30 days. The scores themselves don't change.

## 8. Tiers

This skill produces **Self-reported** profiles: level stops at L4, ownership at 3. Captured (21+ days of live hook capture with an intact hash chain), Corroborated (5+ tasks matched to the developer's commits) and Verified (an AI-allowed HirePrise test in the last 6 months at 50+, interview taken, and the consistency check: no sub-skill 2+ above the live test's, and no `autopilot` live pattern unless the archetype is Delegator or Autopilot) need the Pairprint service.

## 9. Integrity

Likely-pasted openings (cap Context at 3; −0.07 confidence each, up to −0.35), machine-regular turn timing (coefficient of variation < 0.2 over 20+ turns in over 10% of sessions; −0.15), broken records (more than 3 entries whose parent is missing, in over 5% of sessions; −0.1), duplicate session ids (−0.1). Integrity signals lower confidence; they never accuse. AI-text detectors are not used.

## 10. Where the code interprets the spec

- The spec's sensitive list is extended with secrets, credentials, kubernetes, helm, `.tf`/`.tfvars`, workflows and Dockerfile; docs and tests never count.
- `rm -rf` of build output, temp folders or project subfolders is routine, not destructive (see section 2).
- Risky actions are also covered by a full-credit check after their batch, or (commands) by the person naming the command.
- Out-of-order timestamps are **not** a broken-record signal: Claude Code 2.1 writes assistant and queued entries late as normal behaviour (about 1,200 jumps in 270 files on the PC this was built on).
- Edits that another session or a subagent made to the same file in the 15 minutes before an `edited_text_file` attachment are not counted as the person's own edits; neither are changes after a formatter, `git checkout`/`pull`/`stash` or install command in the same turn.
- User-level instructions and project memory files count as standing instructions for half credit.
- Browser screenshots, snapshots and console reads count as "run" checks, so UI work can be verified the way tests verify back-end work.
- D5's "any v with the last batch unchecked" is read as a cap of 2.
- D8's "tested it" needs a run the person owned after the last batch, so earlier pastes don't cover a final, untested change.
- An abandoned episode without a loop scores 1; the spec doesn't say.
- The spec's 3-hour "no gap over 10 minutes" cadence rule is computed (`steady_3h_sessions` in details.json) but not used, because focused human work trips it.
- Archetype hysteresis (a new primary must lead by 0.15 on two weekly runs) needs history, so a single run doesn't apply it.
- A paste the client marked (`<pasted_content>` blocks) of 200+ characters of prose, under fewer than 200 typed characters, counts as a pasted opening even without timing; it still earns `points_to_material`, and quotes and intent checks come only from the typed words.
- A short turn the pattern labeller can't place is `steer` when it has 3+ typed words, `other` when it is thanks or small talk.
- Sensitive path words must be whole segments: `deploy.py`, `deploy_watch.py` and `auth/` count, a component named `DeploymentSelect.tsx` or `AuthorCard.tsx` doesn't.
- A command segment that only searches or prints text (`grep`, `rg`, `echo`, `cat`, `sed -n`, `git log`/`commit`…) is never destructive, and quoted strings are ignored, so a grep for "terraform apply" runs nothing.
- `|| true` / `|| exit 0` weaken a check only when the segment before them is a test, check or build. A brand-new file is never a weakened check, whatever it contains: weakening needs an edit to code that already existed.
- For orchestration, skills the agent invoked count only when they are the person's own (in `~/.claude/skills`, `~/.claude/commands` or the project's `.claude/`); slash commands the person typed always count.
- Report quotes drop links and email addresses as well as secrets.
- The spec's worked example puts Task A in `api/auth.py` and calls it C2, but `auth` is a sensitive path, which makes it C3. The self-test uses `api/routes.py` to keep the example's numbers.

## 11. Finding the tasks behind a score

`details.json` holds `tasks`: one object per task with `date`, `project`, `size`, `lines`, `files`, `humans`, `scores` (per-dimension 0–4), `episodes`, `level`, `fvj`, `v`, `unreviewed_span`, `uncovered_risky`, `context_points`, `ownership_basis`, `check_kinds`, `coaching` and a clipped `opener`. `detail.drivers` has the aggregates shown in the report. To explain a low dimension, filter tasks where that score is 0 or 1 and read their `opener` and fields; don't re-read the raw logs unless the person asks.
