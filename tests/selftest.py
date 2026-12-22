"""Self-test for Agent Wrapped: `python scripts/wrapped.py selftest`.

Runs Pairprint's engine test, then feeds every reader a small made-up log in its agent's format and checks
the counts, the copy handling, and that no prompt text, path or project name reaches payload.json or a card.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts"))
sys.path.insert(0, HERE)

import aw_agents  # noqa: E402
import aw_cards  # noqa: E402
import aw_payload  # noqa: E402
import aw_scan  # noqa: E402
import aw_stack  # noqa: E402
import aw_stats  # noqa: E402
import aw_usage  # noqa: E402
import aw_world  # noqa: E402
import demo_data  # noqa: E402
import engine_selftest  # noqa: E402
import wrapped  # noqa: E402

SECRET = "zebracorn"          # appears in every made-up prompt; must never reach payload.json or a card
PROJECT = "acme-secret-proj"  # the made-up project folder; same rule


def jl(path: str, rows: list) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")


def iso(day: int, hour: int, minute: int = 0) -> str:
    return f"2026-12-{day:02d}T{hour:02d}:{minute:02d}:00.000Z"


# ---------- fixtures ----------

def claude_fixture(root: str) -> None:
    proj = os.path.join(root, "claude", "d--work-" + PROJECT)
    cwd = f"D:\\work\\{PROJECT}"

    def user(i, day, hour, text):
        return {"type": "user", "uuid": f"u{i}", "timestamp": iso(day, hour), "cwd": cwd, "entrypoint": "cli",
                "sessionId": "s1", "message": {"role": "user", "content": text}}

    def asst(mid, day, hour, out, content):
        return {"type": "assistant", "uuid": f"a-{mid}-{out}", "timestamp": iso(day, hour, 1), "cwd": cwd,
                "message": {"id": mid, "model": "claude-opus-5-5", "role": "assistant", "content": content,
                            "usage": {"input_tokens": 10, "output_tokens": out, "cache_read_input_tokens": 100,
                                      "cache_creation_input_tokens": 5}}}

    edit = {"type": "tool_use", "id": "tu-edit", "name": "Edit", "input": {"file_path": f"{cwd}\\app.py", "old_string": "a", "new_string": "b"}}
    scratch = {"type": "tool_use", "id": "tu-scratch", "name": "Write",
               "input": {"file_path": "C:\\Users\\x\\AppData\\Local\\Temp\\t.py", "content": "x\ny"}}
    bash = {"type": "tool_use", "id": "tu-bash", "name": "Bash", "input": {"command": "cd app && pytest -q"}}
    rows = [
        user(1, 1, 10, f"please fix the {SECRET} login bug"),
        asst("m1", 1, 10, 40, [{"type": "text", "text": "Looking."}]),
        asst("m1", 1, 10, 50, [edit]),  # same reply split over two lines: counts once, at its largest usage
        {"type": "user", "uuid": "r1", "timestamp": iso(1, 10, 2), "toolUseResult": {"filePath": f"{cwd}\\app.py",
         "structuredPatch": [{"lines": [" ctx", "-old", "+new1", "+new2"]}]},
         "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "tu-edit", "content": "ok"}]}},
        asst("m2", 1, 11, 30, [scratch, bash]),
        {"type": "user", "uuid": "r2", "timestamp": iso(1, 11, 2), "toolUseResult": {"type": "create", "filePath": "C:\\Users\\x\\AppData\\Local\\Temp\\t.py",
         "content": "x\ny"}, "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "tu-scratch", "content": "ok"}]}},
        user(3, 2, 23, "k"),
        asst("m3", 2, 23, 20, [{"type": "text", "text": "Done."}] + [
            {"type": "tool_use", "id": f"tu-skill{i}", "name": "Skill", "input": {"skill": "anthropic-skills:skill-creator"}} for i in range(3)]),
    ]
    jl(os.path.join(proj, "s1.jsonl"), rows)
    # a resumed session that copied m1 and the edit result: neither may count twice
    jl(os.path.join(proj, "s2.jsonl"), [dict(rows[0], sessionId="s2"), rows[2], rows[3],
                                        user(9, 3, 9, f"why does {SECRET} fail?"), asst("m9", 3, 9, 15, [{"type": "text", "text": "Because."}])])
    jl(os.path.join(proj, "s1", "subagents", "agent-1.jsonl"), [
        {"type": "assistant", "timestamp": iso(1, 10, 5), "message": {"id": "sub1", "model": "claude-haiku-5-5", "role": "assistant",
         "content": [{"type": "text", "text": "found it"}], "usage": {"input_tokens": 1, "output_tokens": 7}}}])


def codex_fixture(root: str) -> None:
    day = os.path.join(root, "codex", "sessions", "2026", "12", "05")
    meta = {"type": "session_meta", "timestamp": iso(5, 9), "payload": {"id": "cx1", "cwd": f"/home/u/{PROJECT}", "originator": "codex_cli_rs",
                                                                        "source": "cli", "cli_version": "0.142.0"}}
    patch = "*** Begin Patch\n*** Update File: src/a.go\n@@\n-old\n+new\n+more\n*** End Patch"
    jl(os.path.join(day, "rollout-2026-12-05T09-00-00-cx1.jsonl"), [
        meta,
        {"type": "turn_context", "timestamp": iso(5, 9), "payload": {"model": "gpt-5.5-codex", "approval_policy": "on-request"}},
        {"type": "response_item", "timestamp": iso(5, 9), "payload": {"type": "message", "role": "user",
                                                                       "content": [{"type": "input_text", "text": "<environment_context>x</environment_context>"}]}},
        {"type": "event_msg", "timestamp": iso(5, 9, 1), "payload": {"type": "user_message", "message": f"add a {SECRET} endpoint"}},
        {"type": "response_item", "timestamp": iso(5, 9, 2), "payload": {"type": "function_call", "name": "exec_command",
                                                                          "arguments": json.dumps({"cmd": "go test ./..."}), "call_id": "c1"}},
        {"type": "response_item", "timestamp": iso(5, 9, 3), "payload": {"type": "custom_tool_call", "name": "apply_patch", "input": patch, "call_id": "c2"}},
        {"type": "token_usage_record", "timestamp": iso(5, 9, 4), "payload": {"response_id": "r1", "model": "gpt-5.5-codex",
         "usage": {"input_tokens": 900, "cached_input_tokens": 800, "output_tokens": 120}}},
        {"type": "token_usage_record", "timestamp": iso(5, 9, 4), "payload": {"response_id": "r1", "model": "gpt-5.5-codex",
         "usage": {"input_tokens": 900, "cached_input_tokens": 800, "output_tokens": 120}}},
        {"type": "token_usage_record", "timestamp": iso(5, 9, 5), "payload": {"response_id": "r2", "model": "gpt-5.5-codex",
         "usage": {"input_tokens": 1000, "cached_input_tokens": 900, "output_tokens": 80}}},
    ])
    # an older build: only running totals in token_count, repeated
    tc = lambda total, out: {"type": "event_msg", "timestamp": iso(6, 9, 2), "payload": {"type": "token_count", "info": {  # noqa: E731
        "total_token_usage": {"input_tokens": total - out, "cached_input_tokens": 100, "output_tokens": out, "total_tokens": total}}}}
    jl(os.path.join(day, "rollout-2026-12-06T09-00-00-cx2.jsonl"), [
        dict(meta, payload=dict(meta["payload"], id="cx2")),
        {"type": "turn_context", "timestamp": iso(6, 9), "payload": {"model": "gpt-5.5"}},
        {"type": "event_msg", "timestamp": iso(6, 9, 1), "payload": {"type": "user_message", "message": "continue"}},
        tc(500, 50), tc(500, 50), tc(900, 70)])


def gemini_fixture(root: str) -> str:
    home = os.path.join(root, "gemini", ".gemini")
    with open(os.path.join(*_mk(home), "projects.json"), "w", encoding="utf-8") as fh:
        json.dump({"projects": {f"/home/u/{PROJECT}": "proj"}}, fh)
    chats = os.path.join(home, "tmp", "proj", "chats")
    jl(os.path.join(chats, "session-2026-12-07T10-00-gm1.jsonl"), [
        {"sessionId": "gm1", "projectHash": "h", "startTime": iso(7, 10), "kind": "main"},
        {"id": "u1", "timestamp": iso(7, 10), "type": "user", "content": [{"text": f"review the {SECRET} module"}]},
        {"id": "g1", "timestamp": iso(7, 10, 1), "type": "gemini", "content": "", "model": "gemini-3-pro-preview",
         "tokens": {"input": 500, "output": 10, "cached": 400, "thoughts": 5}},
        {"id": "g1", "timestamp": iso(7, 10, 1), "type": "gemini", "content": "Reviewed.", "model": "gemini-3-pro-preview",
         "tokens": {"input": 500, "output": 40, "cached": 400, "thoughts": 10},
         "toolCalls": [{"name": "run_shell_command", "args": {"command": "cargo test"}, "status": "success"},
                       {"name": "replace", "args": {"file_path": f"/home/u/{PROJECT}/src/lib.rs", "old_string": "a\nb", "new_string": "a\nc\nd"},
                        "status": "success"},
                       {"name": "write_file", "args": {"file_path": f"/home/u/{PROJECT}/src/new.rs", "content": "1\n2\n3"}, "status": "cancelled"}]},
        {"id": "t1", "timestamp": iso(7, 10, 2), "type": "user", "content": [{"functionResponse": {"name": "run_shell_command"}}]},
        {"id": "u2", "timestamp": iso(7, 10, 3), "type": "user", "content": [{"text": "this one gets rewound"}]},
        {"$rewindTo": "u2"},
        {"id": "u3", "timestamp": iso(7, 11), "type": "user", "content": [{"text": "/stats"}]},
        {"$set": {"lastUpdated": iso(7, 11)}},
    ])
    return os.path.join(home, "tmp")


def _mk(path: str) -> list[str]:
    os.makedirs(path, exist_ok=True)
    return [path]


def antigravity_fixture(root: str) -> str:
    base = os.path.join(root, "antigravity-cli")
    logs = os.path.join(base, "brain", "ag1", ".system_generated", "logs")
    step = lambda i, **kw: dict({"step_index": i, "status": "DONE", "created_at": iso(8, 14, i)}, **kw)  # noqa: E731
    jl(os.path.join(logs, "transcript_full.jsonl"), [
        step(0, source="USER_EXPLICIT", type="USER_INPUT",
             content=f"<USER_REQUEST>\nship the {SECRET} page\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\ntime\n</ADDITIONAL_METADATA>"),
        step(1, source="MODEL", type="PLANNER_RESPONSE", input_tokens=1000, cache_read_tokens=600, output_tokens=90,
             tool_calls=[{"name": "run_command", "args": {"CommandLine": json.dumps("npm run build"), "Cwd": json.dumps(f"/w/{PROJECT}")}},
                         {"name": "write_to_file", "args": {"TargetFile": json.dumps(f"/w/{PROJECT}/page.tsx"), "CodeContent": json.dumps("a\nb\nc\nd")}}]),
        step(2, source="SYSTEM", type="EPHEMERAL_MESSAGE", content="injected"),
    ])
    jl(os.path.join(base, "history.jsonl"), [{"display": "x", "timestamp": 1796738400000, "workspace": f"/w/{PROJECT}", "conversationId": "ag1"}])
    return base


def cursor_fixture(root: str) -> str:
    user = os.path.join(root, "Cursor", "User")
    os.makedirs(os.path.join(user, "globalStorage"))
    con = sqlite3.connect(os.path.join(user, "globalStorage", "state.vscdb"))
    con.execute("CREATE TABLE cursorDiskKV (key TEXT PRIMARY KEY, value BLOB)")
    con.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value BLOB)")
    comp = {"composerId": "cp1", "createdAt": 1796738400000,
            "fullConversationHeadersOnly": [{"bubbleId": "b1", "type": 1}, {"bubbleId": "b2", "type": 2}, {"bubbleId": "b3", "type": 2}]}
    rows = [("composerData:cp1", json.dumps(comp)),
            ("bubbleId:cp1:b1", json.dumps({"type": 1, "text": f"<user_query>style the {SECRET} button</user_query>", "createdAt": iso(9, 16)})),
            ("bubbleId:cp1:b2", json.dumps({"type": 2, "text": "", "createdAt": iso(9, 16, 1),
                                            "toolFormerData": {"name": "run_terminal_cmd", "params": json.dumps({"command": "npm test"}), "status": "completed"}})),
            ("bubbleId:cp1:b3", json.dumps({"type": 2, "text": "Styled.", "createdAt": iso(9, 16, 2), "modelInfo": {"modelName": "claude-4.5-sonnet"},
                                            "tokenCount": {"inputTokens": 0, "outputTokens": 0}}))]
    con.executemany("INSERT INTO cursorDiskKV VALUES (?, ?)", rows)
    con.commit()
    con.close()
    ws = os.path.join(user, "workspaceStorage", "abc")
    os.makedirs(ws)
    with open(os.path.join(ws, "workspace.json"), "w", encoding="utf-8") as fh:
        json.dump({"folder": f"file:///d%3A/work/{PROJECT}"}, fh)
    con = sqlite3.connect(os.path.join(ws, "state.vscdb"))
    con.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value BLOB)")
    con.execute("INSERT INTO ItemTable VALUES (?, ?)", ("composer.composerData", json.dumps({"allComposers": [{"composerId": "cp1"}]})))
    con.commit()
    con.close()
    return user


def grok_fixture(root: str) -> str:
    d = os.path.join(root, "grok", "agent-host", "sessions", "gk1")
    os.makedirs(d)
    with open(os.path.join(d, "meta.json"), "w", encoding="utf-8") as fh:
        json.dump({"schemaVersion": 1, "sessionId": "gk1", "origin": "cli", "workspacePaths": [f"/w/{PROJECT}"]}, fh)
    with open(os.path.join(d, "usage.json"), "w", encoding="utf-8") as fh:
        json.dump({"turns": [{"endedAt": 1796738400000, "inputTokens": 300, "outputTokens": 30, "cachedReadTokens": 200,
                              "modelUsage": {"grok-code-2": {}}}]}, fh)
    return os.path.join(root, "grok", "agent-host", "sessions")


# ---------- the test ----------

def stack_fixture(root: str) -> str:
    """A project with known dependencies, private package names that must never come out, and a node_modules to skip."""
    proj = os.path.join(root, "projects", PROJECT)
    files = {
        "web/package.json": json.dumps({"dependencies": {"next": "16", "react": "19", f"@{PROJECT}/ui": "1"},
                                        "devDependencies": {"vitest": "3", f"{SECRET}-lib": "1"}}),
        "api/requirements.txt": f"fastapi==0.120\npymongo>=4\n{SECRET}-utils==1\n# flask is only a comment\n",
        "infra/main.tf": 'terraform {\n  required_providers {\n    azurerm = { source = "hashicorp/azurerm" }\n  }\n}\n',
        ".github/workflows/ci.yml": "on: push\n",
        "web/node_modules/vue/package.json": json.dumps({"name": "vue", "dependencies": {"vue": "3"}}),
        "Dockerfile": "FROM python:3.13\n",
    }
    for rel, text in files.items():
        path = os.path.join(proj, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    return proj


def run() -> dict:
    results, failed = [], []

    def check(name, got, want):
        ok = got == want
        results.append(("PASS " if ok else "FAIL ") + name + ("" if ok else f": got {got!r}, want {want!r}"))
        if not ok:
            failed.append(name)

    eng = engine_selftest.run()
    check("Pairprint engine selftest", eng["failed"], 0)

    check("model name: Claude", aw_stats.model_name("claude-opus-5-5"), "Opus 5.5")
    check("model name: dated Claude", aw_stats.model_name("claude-3-5-sonnet-20241022"), "Sonnet 3.5")
    check("model name: GPT", aw_stats.model_name("gpt-5.5-codex"), "GPT-5.5 Codex")
    check("model name: Gemini", aw_stats.model_name("gemini-3-pro-preview"), "Gemini 3 Pro Preview")
    check("shell word skips cd and env", aw_usage.shell_word("cd app && FOO=1 pytest -q"), "pytest")
    check("shell word: python3 is python", aw_usage.shell_word("python3 x.py"), "python")
    check("plain words: a short reply prints", aw_stats.plain_words("ok go ahead"), True)
    check("plain words: a token never prints", aw_stats.plain_words("ghp_x7Hk2"), False)
    check("plain words: a name never prints", aw_stats.plain_words("fix acme login"), False)
    check("temp files don't count as lines", aw_usage.countable("C:\\Users\\x\\AppData\\Local\\Temp\\t.py"), False)
    check("thanks: short forms count", [bool(aw_stats.THANKS_RX.search(t)) for t in ("ok ty", "thx!", "thank you so much", "cheers")],
          [True] * 4)
    check("thanks: words that contain them don't", [bool(aw_stats.THANKS_RX.search(t)) for t in ("type it", "thanksgiving menu")],
          [False] * 2)
    check("skill name drops the plugin and the slash", aw_stats.skill_name("/anthropic-skills:Skill-Creator do x"), "skill-creator")

    code = {n: aw_world.code_sentence(aw_world.code_match(n)) for n in (1240, 31_220, 205_756, 1_920_000)}
    check("world: famous code, never more than the agents wrote", code,
          {1240: "About 9% of the code in MS-DOS 1.25.", 31_220: "More code than MS-DOS 1.25, twice over.",
           205_756: "More code than Apollo 11 and DOOM combined.", 1_920_000: "More code than Quake III Arena, 5 times over."})
    check("world: multiples round down", [aw_world.times(x) for x in (1.26, 1.99, 10.9)], ["1\u00bc", "1\u00be", "10"])
    check("world: typing spans", [aw_world.span(h) for h in (12_099, 251, 3)], ["almost 6 years", "over 6 work weeks", "3 hours"])
    for key, want in (("orchestrator", 10), ("shapeshifter", None), ("reviewer", None)):
        check(f"world: usage rank for {key}", (demo_data.stats(key)["world"].get("rank") or {}).get("top"), want)
    small = demo_data.stats("investigator")["world"]
    check("world: a small year gets no team or rank", [k in small for k in ("team", "rank", "longest")], [False, False, False])
    check("world: every comparison names its source",
          all(v.get("source") in aw_world.SOURCES or k == "hours" for k, v in demo_data.stats("vibe_coder")["world"].items()), True)

    tmp = tempfile.mkdtemp(prefix="aw-selftest-")
    try:
        claude_fixture(tmp)
        codex_fixture(tmp)
        gtmp = gemini_fixture(tmp)
        agy = antigravity_fixture(tmp)
        cur = cursor_fixture(tmp)
        grok = grok_fixture(tmp)

        u = aw_usage.claude_usage(os.path.join(tmp, "claude"), None)
        tot = sum((r["tokens"] for r in u), start=__import__("collections").Counter())
        check("claude: a split or copied reply counts once", tot["output"], 50 + 30 + 20 + 15 + 7)
        check("claude: the subagent's model counts", sorted({m for r in u for m in r["replies"]}), ["claude-haiku-5-5", "claude-opus-5-5"])
        check("claude: a copied edit result counts once, scratch files never", sum(r["added"] for r in u), 2)
        check("claude: surface from entrypoint", {r["surface"] for r in u if r["surface"]}, {"Terminal"})

        cx = aw_usage.codex_file(os.path.join(tmp, "codex", "sessions", "2026", "12", "05", "rollout-2026-12-05T09-00-00-cx1.jsonl"), None)
        check("codex: token records counted once per response", (cx["tokens"]["output"], cx["tokens"]["cache_read"], cx["tokens"]["input"]),
              (200, 1700, 200))
        check("codex: apply_patch lines", (cx["added"], cx["removed"]), (2, 1))
        check("codex: shell word", dict(cx["shell"]), {"go": 1})
        cx2 = aw_usage.codex_file(os.path.join(tmp, "codex", "sessions", "2026", "12", "05", "rollout-2026-12-06T09-00-00-cx2.jsonl"), None)
        check("codex: old builds use the last running total", (cx2["tokens"]["output"], sum(cx2["replies"].values())), (70, 2))

        gs, gu = aw_agents.gemini_file(aw_agents.gemini_files(gtmp, None)[0][0], "proj", None, aw_agents.gemini_projects(gtmp), None)
        check("gemini: rewound and tool-result messages are not prompts",
              [ev["text"] for ev in gs["events"] if ev["k"] == "human"], [f"review the {SECRET} module", "/stats"])
        check("gemini: last line per message wins; thoughts count as output", (gu["tokens"]["output"], gu["tokens"]["input"]), (50, 100))
        check("gemini: replace counts a diff, a cancelled write counts nothing", (gu["added"], gu["removed"]), (2, 1))
        check("gemini: project folder from projects.json", gs["cwd"], f"/home/u/{PROJECT}")

        files = aw_agents.antigravity_files(agy, None)
        ags, agu = aw_agents.antigravity_file(files[0][0], files[0][1], aw_agents.antigravity_workspaces(agy), None)
        check("antigravity: the request inside USER_REQUEST is the prompt",
              [ev["text"] for ev in ags["events"] if ev["k"] == "human"], [f"ship the {SECRET} page"])
        check("antigravity: no model is logged, tokens are", (dict(agu["replies"]), agu["tokens"]["output"]), ({"": 1}, 90))
        check("antigravity: write_to_file lines and run_command", (agu["added"], dict(agu["shell"])), (4, {"npm": 1}))

        cs, cu = aw_agents.cursor_read(cur, None)
        check("cursor: prompt from user_query", [ev["text"] for s in cs for ev in s["events"] if ev["k"] == "human"], [f"style the {SECRET} button"])
        check("cursor: model named, no tokens", (dict(cu[0]["replies"]), cu[0]["tokens"]["output"]), ({"claude-4.5-sonnet": 1}, 0))
        check("cursor: project folder from workspaceStorage", cs[0]["cwd"], f"d:/work/{PROJECT}")

        ks, ku = aw_agents.grok_read(grok, None)
        check("grok build: one turn is one prompt with no words", [ev["text"] for ev in ks[0]["events"]], [""])
        check("grok build: cached tokens split out", (ku[0]["tokens"]["input"], ku[0]["tokens"]["cache_read"]), (100, 200))

        sessions, usage, sources = aw_scan.scan(None, os.path.join(tmp, "claude"), os.path.join(tmp, "codex", "sessions"), gtmp, agy,
                                                skip={"cursor", "grok-build"}, workers=1)
        sessions += cs + ks
        usage += cu + ku
        check("scan finds four agents", sorted(sources), ["antigravity", "claude-code", "codex", "gemini-cli"])
        st = aw_stats.build(sessions, usage, None, 365)
        check("stats: every agent with prompts is listed", sorted(a["key"] for a in st["agents"]),
              ["antigravity", "claude-code", "codex", "cursor", "gemini-cli", "grok-build"])
        check("stats: a prompt repeated by a resumed session counts once",
              sum(1 for s in sessions if s["tool"] == "claude-code" for ev in s["events"] if ev.get("k") == "human" and SECRET + " login" in (ev.get("text") or "")) >= 2
              and st["agents"][[a["key"] for a in st["agents"]].index("claude-code")]["prompts"] == 3, True)
        check("stats: unknown models are left out of the model list", all(m["name"] != "Unknown" for m in st["models"]), True)

        payload = json.dumps(aw_payload.build(st, "test"))
        check("payload holds no prompt text", SECRET in payload, False)
        check("payload holds no project or path", PROJECT in payload or "/home/" in payload or "\\\\" in payload, False)
        cards = aw_cards.render_cards(st)
        check("seven cards", [n for n, _ in cards], ["type", "model", "tokens", "lines", "clock", "fun", "summary"])
        text = " ".join(c for _, c in cards) + aw_cards.caption(st)
        check("cards and captions hold no prompt text or project", SECRET in text or PROJECT in text, False)
        check("cards never print None or nan", any(bad in text for bad in (">None<", "nan%", "None ")), False)

        f = st["fun"]
        check("skills: Skill calls count, an agent's own /stats doesn't", (f["top_skill"], f["skills_used"]), (("skill-creator", 3), 1))
        facts = dict((t, b) for b, t in aw_cards.fun_facts(st))
        check("fun card: please and thank-you tile, singular", facts.get("Time you said please to an AI, and not one thank-you."), "1")
        check("fun card: go-to skill tile", "Runs of skill-creator, your go-to skill." in facts, True)
        hidden = dict(st, fun=dict(f, top_skill_hidden=True))
        htext = " ".join(c for _, c in aw_cards.render_cards(hidden)) + aw_cards.caption(hidden)
        check("--hide-skill keeps the name off cards, captions and payload",
              ("skill-creator" in htext, aw_payload.build(hidden, "t")["top_skill"]["name"]), (False, "custom"))
        ev = aw_payload.build(st, "test")["evaluation"]
        check("evaluation: private, by rules, all eight dimensions",
              (ev["visibility"], ev["method"], len(ev["dimensions"])), ("private", "patterns", 8))
        check("evaluation holds no prompt text or project", any(x in json.dumps(st["evaluation"]) for x in (SECRET, PROJECT)), False)

        proj = stack_fixture(tmp)
        check("stack: frameworks from dependency files, nothing from node_modules or comments",
              sorted(n for n, _ in aw_stack.techs_of(aw_stack.scan_project(proj))),
              sorted(["Next.js", "React", "Vitest", "FastAPI", "MongoDB", "Azure", "Terraform", "GitHub Actions", "Docker"]))
        skip_paths, aw_stack.SKIP_PATHS = aw_stack.SKIP_PATHS, ()  # the fixture itself lives in a temp folder
        sk = aw_stack.build(__import__("collections").Counter({proj: 3, os.path.expanduser("~"): 2, "": 1}),
                            [(proj, os.path.join(proj, "api", "main.py")), (proj, "web/app/page.tsx"), (proj, "C:/elsewhere/x.py")],
                            __import__("collections").Counter({"Python": 30, "TypeScript": 10, "Markdown": 50}),
                            __import__("collections").Counter({"Python": 3}), __import__("collections").Counter({"docker": 4, "zebracorn": 9}),
                            aw_stats.NOT_CODE)
        aw_stack.SKIP_PATHS = skip_paths
        check("stack: a temp folder is not a project", aw_stack.project_root(tmp), None)
        shares = {t["name"]: t["share"] for t in sk["technologies"]}
        check("stack: an edit counts for the frameworks above it, not its neighbour's",
              (sk["projects_read"], sk["edits_in_projects_read"], shares["FastAPI"], shares["Next.js"], shares["Docker"], shares["Terraform"]),
              (1, 2, 0.5, 0.5, 1.0, 0.0))
        check("stack: top picks and languages by code lines",
              (sk["top"]["backend"], sk["top"]["frontend"], sk["top"]["cloud"], [(x["name"], x["share"]) for x in sk["languages"]]),
              ("FastAPI", "Next.js", None, [("Python", 0.75), ("TypeScript", 0.25)]))
        check("stack: only known tools", sk["tools"], [{"name": "Docker", "runs": 4}])
        check("stack holds no private package or project name", any(x in json.dumps(sk) for x in (SECRET, PROJECT)), False)

        out = os.path.join(tmp, "out")
        scan = ["--out", out, "--days", "36500", "--claude-dir", os.path.join(tmp, "claude"), "--codex-dir",
                os.path.join(tmp, "codex", "sessions"), "--gemini-dir", gtmp, "--antigravity-dir", agy,
                "--skip", "cursor,grok-build", "--no-render"]
        sh = wrapped.cmd_sharpen(wrapped.parser().parse_args(["sharpen"] + scan))
        batches = sh.get("sharpen", {}).get("label_batches", [])
        check("sharpen: writes label batches and a saved scan", (len(batches) >= 1, os.path.isfile(os.path.join(out, "work", "usage.json"))),
              (True, True))
        check("status: the unlabelled batch is missing", len(wrapped.cmd_status(wrapped.parser().parse_args(["status", "--out", out]))["missing"]),
              len(batches))
        for b in batches:
            with open(b, encoding="utf-8") as fh:
                turns = json.load(fh)["turns"]
            labels = {t["id"]: {"type": "new_task", "checks": ["names_target", "states_done"], "quote": f"fix the {SECRET} login"}
                      for t in turns}
            with open(os.path.join(out, "label", "out", os.path.basename(b)), "w", encoding="utf-8") as fh:
                json.dump({"batch": os.path.basename(b)[:-5], "labels": labels}, fh)
        sc = wrapped.cmd_score(wrapped.parser().parse_args(["score", "--out", out, "--no-render"]))
        check("score: the model's labels make it a labelled evaluation",
              (sc.get("evaluation", {}).get("method"), sc.get("evaluation", {}).get("labelled_share", 0) > 0), ("labelled", True))
        check("score: the saved scan gives the same Wrapped", sc.get("headline"), sh.get("headline"))
        with open(os.path.join(out, "evaluation.json"), encoding="utf-8") as fh:
            evj = fh.read()
        with open(os.path.join(out, "report.html"), encoding="utf-8") as fh:
            rep = fh.read()
        check("evaluation.json and the report hold no label quote, prompt or project",
              any(x in evj or x in rep for x in (SECRET, PROJECT)), False)
        check("report has the private evaluation section", "Your AI-fluency profile" in rep, True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    for key in aw_stats.TYPE_ORDER:
        st = demo_data.stats(key)
        cards = aw_cards.render_cards(st)
        check(f"demo {key}: seven cards render", len(cards), 7)
        check(f"demo {key}: every card is marked as a sample", all("Made-up numbers" in c and ">Sample<" in c for _, c in cards), True)

    zero = {k: 0.0 for k in aw_stats.TYPE_NAMES if k != "shapeshifter"}
    tie = aw_stats.pick_types({**zero, "delegator": 0.5, "orchestrator": 0.48})
    check("type: a runner-up within 0.05 is the near type", (tie["key"], tie["near"], tie["secondary"]), ("delegator", "orchestrator", None))
    clear = aw_stats.pick_types({**zero, "delegator": 0.8, "orchestrator": 0.48})
    check("type: a clear winner has no near type", clear["near"], None)
    none = aw_stats.pick_types({**zero, "delegator": 0.45, "orchestrator": 0.44})
    check("type: no fit at 0.5 is a Shapeshifter, with no near type", (none["key"], none["near"]), ("shapeshifter", None))
    st = demo_data.stats("delegator")
    st["sample"] = False
    st["type"].update({k: v for k, v in tie.items() if k.startswith("near")})
    type_card = dict(aw_cards.render_cards(st))["type"]
    check("type card names the near type and keeps one badge",
          ("A hair from The Orchestrator." in type_card, type_card.count('class="pill"')), (True, 2))
    check("caption names the near type", "I'm The Delegator, a hair from The Orchestrator." in aw_cards.caption(st), True)
    check("a real deck carries no sample mark", any("Made-up numbers" in c or ">Sample<" in c for _, c in aw_cards.render_cards(st)), False)

    t0 = datetime(2026, 12, 1, 9).timestamp()
    steps = [t0 + 600 * i for i in range(19)] + [t0 + 3 * 3600 + 1200 + 600 * i for i in range(7)]
    side = [t0 + 300, t0 + 900, t0 + 3 * 3600 + 1500]  # a second session running at the same time
    tw = aw_stats.time_with_agents([{"events": [{"t": t} for t in steps]}, {"events": [{"t": t} for t in side + steps[:3]]}], 2)
    check("time: side-by-side sessions count once, a 20-minute gap is a break",
          (tw["hours"], tw["per_day"], tw["longest_day_h"], tw["longest_stretch_h"]), (4.0, 2.0, 4.0, 3.0))
    check("time: never rounded up", [aw_cards.hours_text(h) for h in (312.9, 3.8, 1.0, 0.6)], ["312 hours", "3.8 hours", "1 hour", "36 minutes"])
    clock = dict(aw_cards.render_cards(st))["clock"]
    check("time card leads with the hours and the daily figure",
          ("Your time" in clock, f"{aw_cards.hours_text(st['time']['hours'])}" in clock.replace("&nbsp;", " ")), (True, True))
    check("caption gives the time with agents", f"about {st['time']['per_day']:g} hours a day" in aw_cards.caption(st), True)
    return {"passed": len([r for r in results if r.startswith("PASS")]), "failed": failed, "results": results}


if __name__ == "__main__":
    res = run()
    print("\n".join(res["results"]))
    raise SystemExit(1 if res["failed"] else 0)
