"""Golden test: the spec's worked example (Task A at L4, Task B at L1), written as real Claude Code log entries.

Run with: agent-wrapped selftest
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import sqlite3
import tempfile

from .. import habits
from ..readers import opencode
from . import pp_claude  # noqa: E402
from . import pp_labels  # noqa: E402
from . import pp_profile  # noqa: E402
from . import pp_tasks  # noqa: E402

CWD = "/fixture/shop-api"
REJECT = ("The user doesn't want to proceed with this tool use. The tool use was rejected (eg. if it was a file edit, "
          "the new_string was NOT written to the file). To tell you how to proceed, the user said:\n")
TRACE = ('Traceback (most recent call last):\n  File "tests/test_cart.py", line 12, in test_total\n'
         "    assert cart.total() == 30\nAssertionError: assert 27 == 30")


class Log:
    def __init__(self, sid, entry="cli"):
        self.sid, self.entry, self.rows, self.n, self.t = sid, entry, [], 0, 0

    def _base(self, typ, dt, **kw):
        self.n += 1
        self.t += dt
        row = {"type": typ, "uuid": f"{self.sid}-{self.n}", "parentUuid": f"{self.sid}-{self.n - 1}" if self.n > 1 else None,
               "timestamp": f"2026-12-01T10:{self.t // 60:02d}:{self.t % 60:02d}.000Z", "sessionId": self.sid, "cwd": CWD,
               "entrypoint": self.entry, "version": "2.1.340", "gitBranch": "main", "isSidechain": False}
        row.update(kw)
        self.rows.append(row)
        return row

    def human(self, text, dt=20, mode="default", **kw):
        return self._base("user", dt, message={"role": "user", "content": [{"type": "text", "text": text}]},
                          origin={"kind": "human"}, promptSource="sdk", permissionMode=mode, **kw)

    def say(self, text, dt=10):
        return self._base("assistant", dt, requestId=f"req_{self.n}", message={"role": "assistant", "model": "m", "content": [{"type": "text", "text": text}]})

    def tool(self, tid, name, inp, dt=5):
        return self._base("assistant", dt, requestId=f"req_{self.n}", message={"role": "assistant", "model": "m",
                          "content": [{"type": "tool_use", "id": tid, "name": name, "input": inp}]})

    def result(self, tid, content, dt=3, is_error=False, tur=None, source="config", **kw):
        return self._base("user", dt, message={"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": content, "is_error": is_error}]},
                          toolUseResult=tur if tur is not None else {}, permissionDecision={"decision": "accept", "source": source}, **kw)

    def edit(self, tid, path, add, rem, dt=5, extra_added=None):
        lines = [f"+line {i}" for i in range(add)] + [f"-old {i}" for i in range(rem)] + (["+" + x for x in extra_added or []])
        self.tool(tid, "Edit", {"file_path": path, "old_string": "a", "new_string": "b"}, dt)
        self.result(tid, f"The file {path} has been updated.", tur={"filePath": path, "structuredPatch": [{"oldStart": 1, "oldLines": rem, "newStart": 1, "newLines": add, "lines": lines}], "userModified": False})

    def write(self, tid, path, n, dt=5):
        self.tool(tid, "Write", {"file_path": path, "content": "x"}, dt)
        self.result(tid, f"File created successfully at: {path}", tur={"type": "create", "filePath": path, "content": "\n".join(f"line {i}" for i in range(n)), "structuredPatch": []})

    def dump(self, folder):
        p = os.path.join(folder, self.sid + ".jsonl")
        with open(p, "w", encoding="utf-8") as fh:
            for r in self.rows:
                fh.write(json.dumps(r) + "\n")
        return p


def task_a(folder):
    g = Log("aaaaaaaa-task-a")
    g.human("In api/routes.py add rate limiting to login: 5 tries a minute per IP, in memory, no Redis. "
            "Done when tests/test_routes.py has a test that gets 429 on the sixth try.", mode="plan")
    g._base("user", 1, message={"role": "user", "content": "<task-notification>agent finished</task-notification>"}, origin={"kind": "task-notification"})
    g._base("user", 1, message={"role": "user", "content": "<system-reminder>meta</system-reminder>"}, isMeta=True)
    g._base("user", 1, message={"role": "user", "content": "subagent prompt"}, isSidechain=True)
    g._base("system", 1, subtype="api_error", content="overloaded")
    g.say("Plan: a sliding-window limiter keyed by IP, wired into the login route, plus a test.")
    g.tool("p1", "ExitPlanMode", {"plan": "limiter inside routes.py"})
    g.result("p1", REJECT + "keep the limiter in its own module", is_error=True, source="user_reject", toolDenialKind="user-rejected", tur="User rejected tool use")
    g.tool("p2", "ExitPlanMode", {"plan": "limiter in api/ratelimit.py"}, dt=30)
    g.result("p2", "User has approved your plan. You can now start coding.", source="user_temporary", tur={"plan": "...", "filePath": "plan.md"})
    g.write("w1", "/fixture/shop-api/api/ratelimit.py", 60)
    g.edit("e1", "/fixture/shop-api/api/routes.py", 20, 0)
    g.write("w2", "/fixture/shop-api/tests/test_routes.py", 70)
    g.say("Done: limiter in api/ratelimit.py, wired into login, test added.")
    g.human("run the tests", dt=60)
    g.tool("b1", "Bash", {"command": "pytest tests/test_routes.py"})
    g.result("b1", "Exit code 1\nFAILED tests/test_routes.py::test_sixth_try - assert 200 == 429", is_error=True)
    g.say("The sixth-try test fails: it gets 200 instead of 429.")
    g.human("The window resets on every request, you build the dict inside the handler, move it to module level.", dt=110)
    g.edit("e2", "/fixture/shop-api/api/ratelimit.py", 15, 15)
    g.say("Moved the window store to module level.")
    g._base("user", 30, message={"role": "user", "content": "<bash-input>pytest tests/test_routes.py</bash-input>"})
    g._base("user", 2, message={"role": "user", "content": "<bash-stdout>1 passed</bash-stdout><bash-stderr></bash-stderr>"})
    g.human("why a deque and not a counter?", dt=40)
    g.say("A deque keeps each attempt's timestamp, so old ones fall out of the window; a counter can't expire them.")
    return g.dump(folder)


def task_b(folder):
    g = Log("bbbbbbbb-task-b")
    g.human(TRACE)
    g.edit("c1", "/fixture/shop-api/src/cart.py", 20, 5)
    g.say("Fixed the rounding in total().")
    for i, (a, r) in enumerate([(6, 6), (4, 4), (3, 3)]):
        g.human(TRACE + "\nstill failing", dt=90)
        g.edit(f"c{i + 2}", "/fixture/shop-api/src/cart.py", a, r)
        g.say("Adjusted the total again.")
    g.human(TRACE + "\nstill failing", dt=90)
    g.edit("c9", "/fixture/shop-api/tests/test_cart.py", 0, 0, extra_added=['@pytest.mark.skip(reason="flaky")'])
    g.say("The test is flaky; I've marked it skipped.")
    g.human("ok thanks, commit it", dt=60)
    g.tool("g1", "Bash", {"command": "git commit -am 'fix cart total'"})
    g.result("g1", "[main 1a2b3c] fix cart total")
    return g.dump(folder)


def scripted(folder):
    g = Log("cccccccc-script", entry="sdk-ts")
    g.human("summarise the repo")
    return g.dump(folder)


def labels_for(sessions):
    want = {
        "In api/routes.py": ("new_task", ["names_target", "states_constraint", "states_done"]),
        "keep the limiter": ("steer", ["names_target"]),
        "run the tests": ("verify_request", ["requests_check"]),
        "The window resets": ("correct", ["cites_specific_output", "adds_hypothesis", "names_target"]),
        "why a deque": ("understand", ["cites_specific_output"]),
        "Traceback": ("error_paste", ["gives_evidence"]),
        "ok thanks": ("approve", []),
    }
    out = {}
    for s in sessions:
        for ev in s["events"]:
            if ev.get("k") != "human":
                continue
            for prefix, (typ, checks) in want.items():
                if ev["text"].startswith(prefix):
                    out[ev["id"]] = {"type": typ, "checks": checks, "quote": "", "src": "model"}
    return out


def title_checks(check):
    """Titles from made-up counts. A count that an agent doesn't record must not read as a zero."""
    def person(*agents, primary="orchestrator", prompts=1000, streak=33, questions=350, interrupts=60):
        each = prompts // len(agents)
        return {"type": {"primary": primary}, "clock": {"hours": [0] * 9 + [prompts // 10] * 10 + [0] * 5, "weekdays": [prompts // 5] * 5 + [0, 0]},
                "agents": [{"agent": a, "recent": {"prompts": each, "sessions": 50},
                            "year": {"prompts": each, "queued_messages": each * 6 // 10 if a == "claude-code" else None}} for a in agents],
                "code": {"words_typed": prompts * 17}, "streaks": {"longest": streak}, "sessions": {"longest_minutes": 300},
                "redirects": {"interrupts": interrupts}, "fun": {"please": 3, "thanks": 1, "shouts": 0, "questions": questions, "clears": 20}}

    check("the title is the strongest habit and the type", habits.title(person("claude-code")),
          {"title": "The Impatient Orchestrator", "title_line": "600 times in the message queue. Couldn't wait for the agent to finish."})
    check("without a queue count the next habit wins", habits.title(person("codex"))["title"], "The No-Days-Off Orchestrator")
    check("a streak covers every log", habits.title({**person("codex", streak=12), "activity": {"longest_streak": 45}})["title_line"], "45 days in a row.")
    check("too little to tell gives the type alone", habits.title(person("claude-code", prompts=40, streak=5)), {"title": "The Orchestrator", "title_line": None})
    check("stops are compared only with agents that record them", habits.title(person("codex", "cursor", interrupts=90))["title"], "The Interrupting Orchestrator")
    unknown = habits.measure(person("cursor", interrupts=0))
    check("a count that isn't recorded is unknown, not zero", [unknown[k][0] for k in ("trigger_happy", "fresh_start", "impatient")], [None] * 3)
    check("an Investigator is never Curious", habits.title(person("codex", primary="investigator", questions=900, streak=5))["title"], "The Investigator")


def opencode_db(path, upgraded):
    """A made-up OpenCode 2 chat: an edit, a tool the person refused, one they refused with a reason, a stop and a command of
    their own. In an upgraded database the first prompt and the edit are in version 1's tables too, under the same ids."""
    start, edit = 1_796_000_000_000, {"filePath": "/shop/cart.py", "oldString": "a", "newString": "b"}

    def tool(name, inp, error=None, **state):
        return {"type": "tool", "id": name, "name": name, "time": {"created": start},
                "state": {"status": "error" if error else "completed", "input": inp, **({"error": error} if error else {}), **state}}

    rows = [("user", {"text": "add a total to the cart"}, []),
            ("assistant", {}, [tool("edit", {**edit, "path": "cart.py"}, metadata={"files": [{"file": "cart.py", "patch": "+b", "additions": 3, "deletions": 1}]})]),
            ("user", {"text": "now push it"}, []),
            ("assistant", {"agent": "plan"}, [tool("shell", {"command": "git push"}, {"type": "aborted", "message": "The user declined this tool call"})]),
            ("idle", {"outcome": "interrupted"}, []),
            ("user", {"text": "run the tests first"}, []),
            ("assistant", {}, [tool("patch", {"patchText": ""}, {"type": "permission.rejected", "message": "use the helper"}),
                               tool("shell", {"command": "rm -r x"}, {"type": "permission.rejected", "message": "Permission denied: shell"})]),
            ("assistant", {}, []),
            ("idle", {"outcome": "interrupted"}, []),
            ("shell", {"command": "npm test", "exit": 0}, [])]
    with contextlib.closing(sqlite3.connect(path)) as con:
        con.executescript("CREATE TABLE session_v2 (id, parent_id, directory, permission, time_created, time_updated);"
                          "CREATE TABLE session_message (id, session_id, type, seq, data); CREATE TABLE session_part (message_id, ordinal, data);")
        con.execute("INSERT INTO session_v2 VALUES ('chat', NULL, '/shop', NULL, ?, ?)", (start, start + 600_000))
        for i, (kind, data, parts) in enumerate(rows):
            con.execute("INSERT INTO session_message VALUES (?, 'chat', ?, ?, ?)", (f"m{i}", kind, i, json.dumps({**data, "time": {"created": start + i * 60_000}})))
            con.executemany("INSERT INTO session_part VALUES (?, ?, ?)", [(f"m{i}", n, json.dumps(p)) for n, p in enumerate(parts)])
        if upgraded:
            con.executescript("CREATE TABLE session (id, parent_id, directory, permission, time_created, time_updated);"
                              "CREATE TABLE message (id, session_id, time_created, data); CREATE TABLE part (id, message_id, data);")
            con.execute("INSERT INTO session SELECT * FROM session_v2")
            old = [("user", {"type": "text", "text": rows[0][1]["text"]}),
                   ("assistant", {"type": "tool", "tool": "edit", "state": {"status": "completed", "input": edit, "metadata": {"filediff": {"additions": 3, "deletions": 1}}}})]
            for i, (role, part) in enumerate(old):
                t = start + i * 60_000
                con.execute("INSERT INTO message VALUES (?, 'chat', ?, ?)", (f"m{i}", t, json.dumps({"role": role, "time": {"created": t}})))
                con.execute("INSERT INTO part VALUES (?, ?, ?)", (f"p{i}", f"m{i}", json.dumps(part)))
        con.commit()
    return path


def opencode_checks(check, folder):
    def counts(*paths):
        got = opencode.read_all(None, None, list(paths))
        evs = [ev for s in got["sessions"] for ev in s["events"]]
        return {"chats": len(got["sessions"]), "year": len(got["year_times"]), "typed": [ev["mode"] or ev["via"] for ev in evs if ev["k"] == "human"],
                "refused": sum(bool(ev.get("rejected")) for ev in evs), "stops": sum(ev["k"] == "interrupt" for ev in evs),
                "own": [ev["cls"] for ev in evs if ev["k"] == "human_cmd"], "lines": (sum(ev.get("add", 0) for ev in evs), sum(ev.get("rem", 0) for ev in evs))}

    want = {"chats": 1, "year": 3, "typed": ["prompt", "plan", "prompt", "reject_reason"], "refused": 2, "stops": 1, "own": ["test"], "lines": (3, 1)}
    new, old, other = (os.path.join(folder, n) for n in ("opencode.db", "upgraded.db", "opencode-next.db"))
    check("OpenCode 2, new install", counts(opencode_db(new, False)), want)
    check("OpenCode 2, upgraded: nothing counts twice", counts(opencode_db(old, True)), want)
    check("OpenCode 2, with the next channel's copy: nothing counts twice", counts(new, opencode_db(other, False)), want)


def run() -> dict:
    results, failed = [], 0

    def check(name, got, want):
        nonlocal failed
        ok = got == want
        failed += not ok
        results.append(("PASS " if ok else "FAIL ") + f"{name}: got {got!r}" + ("" if ok else f", want {want!r}"))

    tmp = tempfile.mkdtemp(prefix="pairprint-selftest-")
    orig = pp_claude.standing_check_files
    pp_claude.standing_check_files = lambda *a, **k: False
    try:
        pa, pb, pc = task_a(tmp), task_b(tmp), scripted(tmp)
        sa, sb, sc = (pp_claude.read_session(p) for p in (pa, pb, pc))
        check("scripted session dropped", sc["script"], True)
        ha = [ev for ev in sa["events"] if ev["k"] == "human"]
        check("Task A human turns (noise filtered)", [ev["via"] for ev in ha], ["prompt", "reject_reason", "prompt", "prompt", "prompt"])
        check("Task A person ran a check", [ev["cls"] for ev in sa["events"] if ev["k"] == "human_cmd"], ["test"])
        labels = {**pp_labels.pattern_labels([sa, sb]), **labels_for([sa, sb])}
        ta = pp_tasks.segment(sa, labels)
        tb = pp_tasks.segment(sb, labels)
        check("Task A is one task", len(ta), 1)
        check("Task B is one task", len(tb), 1)
        a = pp_tasks.analyse(ta[0], labels)
        b = pp_tasks.analyse(tb[0], labels)
        check("Task A size", a["size"], "C2")
        want_a = {"context": 4, "planning": 4, "delegation": 4, "steering": 4, "verification": 4, "ownership": 3}
        for d, v in want_a.items():
            check(f"Task A {d}", a["scores"].get(d), v)
        check("Task A recovery episodes", [e["score"] for e in a["episodes"]], [4])
        check("Task A level", a.get("level"), 4)
        check("Task B size", b["size"], "C1")
        want_b = {"context": 2, "planning": None, "delegation": 4, "steering": 0, "verification": 2, "ownership": 0}
        for d, v in want_b.items():
            check(f"Task B {d}", b["scores"].get(d), v)
        check("Task B recovery episodes", [e["score"] for e in b["episodes"]], [0])
        check("Task B weakened check accepted", b["weak_accepted"], True)
        check("Task B level", b.get("level"), 1)
        check("shrinkage: 8 small tasks at 4", pp_profile.shrink([(1, 4)] * 8)[0], 86)
        check("shrinkage: 30 small tasks at 4", pp_profile.shrink([(1, 4)] * 30)[0], 95)
        from .pp_common import classify_command, is_sensitive, quote, weakens_command
        check("grep pattern naming a destructive command runs nothing",
              classify_command('sed -n 1,9p main.tf; grep -n "plan\\|terraform apply" ci.yml | head', "/r"), "other")
        check("terraform apply is destructive", classify_command("cd infra && terraform apply -auto-approve", "/r"), "destructive")
        check("|| true after a grep is not a weakened check", weakens_command("grep -c x a.ts || true; npm run build", "build"), False)
        check("|| true after pytest is a weakened check", weakens_command("pytest -q || true", "test"), True)
        check("a component named Deployment… is not sensitive", is_sensitive("src/DeploymentSelect.tsx"), False)
        check("scripts/deploy.py is sensitive", is_sensitive("scripts/deploy.py"), True)
        check("quotes drop links", quote("see https://example.com/x?a=1 now"), "see [link] now")
        pasted = 'make it like this\n<pasted_content id="1">\n' + "A brief about the page layout. " * 12 + '\n</pasted_content id="1">'
        check("quotes keep only typed words", quote(pasted), "make it like this [pasted]")
        pl = pp_labels.pattern_label({"text": pasted, "prev_agent": "done"}, False)
        check("a prose paste is material, the tags are not a target",
              ("points_to_material" in pl["checks"], "names_target" in pl["checks"]), (True, False))
        check("a short correction is a steer", pp_labels.pattern_label({"text": "round after adding tax, not before"}, False)["type"], "steer")
        check("thanks is other", pp_labels.pattern_label({"text": "thanks!"}, False)["type"], "other")
        title_checks(check)
        opencode_checks(check, tmp)
        pat = pp_labels.pattern_labels([sa, sb])
        typed = [pat[ev["id"]]["type"] for ev in ha]
        results.append(f"INFO pattern labels for Task A turns: {typed}")
    finally:
        pp_claude.standing_check_files = orig
        shutil.rmtree(tmp, ignore_errors=True)
    return {"passed": len([r for r in results if r.startswith("PASS")]), "failed": failed, "results": results}


if __name__ == "__main__":
    res = run()
    print("\n".join(res["results"]))
    raise SystemExit(1 if res["failed"] else 0)
