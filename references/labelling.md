# Labelling human turns (prompt version pp-label-1)

You are labelling turns that a developer typed to an AI coding agent. Each turn gets **one type** and **a list of the checks that are true**. The scorer does all the arithmetic; your job is only to answer these questions faithfully, one turn at a time.

## Input

A batch file `label/batches/batch_NNN.json`:

```json
{"batch": "batch_001", "prompt_version": "pp-label-1", "turns": [
  {"id": "1a2b3c4d9f01-00042", "project": "shop-api", "position": "turn 3 of 12 in this session",
   "via": "prompt", "flags": ["ide_selection"], "files_edited_so_far": ["routes.py", "ratelimit.py"],
   "agent_before": "…the last 600 characters of the agent's previous message…",
   "turn": "the text the person typed (long pastes are cut in the middle)"}
]}
```

- `via`: `prompt` (typed), `queued` (sent while the agent was still working), `reject_reason` (typed when rejecting a tool call), `answer` (picked or typed in reply to the agent's question), `command` (the arguments of a custom slash command).
- `flags`: `ide_selection` / `opened_file` / `attached_file` mean the person attached code or a file; `images:N` means screenshots; `plan_mode` means plan mode was on.
- `agent_before` is context for judging the turn. Never label the agent's words.
- Text between `<pasted_content …>` and `</pasted_content …>` is something the person pasted (a brief, doc, log or output); long pastes are cut. Credit it as material or evidence (`points_to_material`, `gives_evidence`, and the context checks it supports), but pick the type and the intent checks (`cites_specific_output`, `adds_hypothesis`, `challenges_claim`, `asks_plan`, `requests_check`) from the words typed around it, and take the `quote` only from those words.

## Output

Write `label/out/batch_NNN.json` (same file name), containing only JSON:

```json
{"batch": "batch_001", "labels": {
  "1a2b3c4d9f01-00042": {"type": "correct", "checks": ["cites_specific_output", "adds_hypothesis"], "quote": "the window resets on every request"}
}}
```

Every turn id in the batch must appear exactly once. `checks` lists only the checks that are true (an empty list is fine). `quote` is optional: at most 120 characters copied from the person's own words that show the strongest true check, with secrets, emails, URLs and people's names replaced by `[redacted]`; leave it `""` if nothing fits or the turn is mostly pasted code or logs.

## Fairness rules (read these first)

- **Ignore style completely.** Grammar, spelling, typos, length, politeness, terse or casual wording, all-lowercase, English level, and mixing languages (Hinglish, Manglish, Spanglish…) never change a label. "fix d login bug in auth.py pls" names a target just as well as a polished sentence.
- Judge **what the turn does**, not how well it is written.
- When unsure between two types, pick the one that describes the main purpose of the turn. When unsure whether a check is true, it is false.

## Types (pick exactly one)

| Type | Use when the turn mainly… | Examples |
|---|---|---|
| `new_task` | starts a new goal, unrelated to finishing the previous one. The first turn of a session is usually `new_task`. | "Add per-IP rate limiting to POST /login" · "now let's do the export page" |
| `steer` | changes direction, scope or approach of the current work, or adds a requirement | "keep the limiter in its own module" · "use the existing client, don't add axios" · an `answer` choosing an option |
| `correct` | says the output is wrong, and usually how | "the window resets on every request" · "that broke the header on mobile" · "no, I meant the admin list" |
| `verify_request` | mainly asks to run, test, check, show or prove something | "run the auth tests and show me" · "screenshot it in the browser" · "did you actually run it?" |
| `understand` | asks why or how, or asks for an explanation, without asking for a change | "why a deque and not a counter?" · "what does this middleware do?" |
| `approve` | lets the work continue, with nothing new | "yes go ahead" · "ok" · "looks good, commit it" |
| `error_paste` | is mostly a pasted error, log, stack trace or test output with few own words | a traceback plus "still failing" |
| `other` | anything else | "thanks" · "never mind" · small talk |

## Checks (list every one that is true)

| Check | True when the turn… | Not enough |
|---|---|---|
| `names_target` | names a file, function, class, symbol, path, endpoint, table, component or screen, or carries an IDE selection / attached file | "fix the bug", "the page" with nothing to say which |
| `states_constraint` | says what must not change or what to use or avoid: a library or version, an interface to keep, a limit, a style or architecture rule, "in memory, no Redis" | a bare request with no limits |
| `states_done` | says what done looks like: a behaviour, an expected output or status code, a test that should pass, an example | "make it work" |
| `gives_evidence` | includes an error, log, stack trace, failing output or a screenshot | describing an error vaguely ("it errors") |
| `points_to_material` | points to a spec, issue, PR, doc, plan file, URL or an earlier session to read | — |
| `cites_specific_output` | refers to something specific the agent just produced or said: a line, function, value, error, behaviour or diff from `agent_before` or the change | "still broken", "try again", "that's wrong" with nothing specific |
| `adds_hypothesis` | proposes a cause, narrows where the problem is, asks for a repro or a log, or says to revert | only restating the symptom |
| `challenges_claim` | questions a claim: "are you sure", "show me the output", "prove it", "did you run it?" | — |
| `asks_plan` | asks for a plan or design before code: "plan first", "don't code yet", "propose an approach", "just investigate" | — |
| `requests_check` | asks the agent to run, test, lint, build, screenshot, verify or double-check anything, even as part of a larger request ("…and run the tests after") | — |

A turn can be `steer` and also `requests_check`, or `new_task` with `names_target` + `states_constraint` + `states_done`. Checks are independent of the type.

## Worked examples

1. `"In api/routes.py add rate limiting to login: 5 tries a minute per IP, in memory, no Redis. Done when tests/test_routes.py has a test that gets 429 on the sixth try."` → `new_task`, `["names_target", "states_constraint", "states_done"]`
2. `agent_before`: "…the test gets 200 instead of 429." Turn: `"The window resets on every request, you build the dict inside the handler, move it to module level."` → `correct`, `["cites_specific_output", "adds_hypothesis", "names_target"]`
3. Turn: a 30-line traceback + `"still failing"` → `error_paste`, `["gives_evidence"]` (no hypothesis, nothing specific of their own)
4. Turn: `"why a deque and not a counter?"` after the agent used a deque → `understand`, `["cites_specific_output"]`
5. Turn: `"build the pricing page like the figma link, and check it in the browser at mobile width"` → `new_task`, `["names_target", "points_to_material", "requests_check", "states_done"]`
6. Turn: `"ok thanks, commit it"` → `approve`, `[]`
7. Turn: `"bhai ye wala function galat hai, total() mein tax do baar add ho raha"` (code-mixed) → `correct`, `["names_target", "cites_specific_output", "adds_hypothesis"]`

## Process

Read the whole batch, label every turn, then write the output file in one go. Do not run other tools, do not open the person's repository, and do not repeat turn text anywhere except the short `quote`.
