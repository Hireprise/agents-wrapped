"""Constants, patterns and small helpers shared by every Pairprint module."""
from __future__ import annotations

import json
import math
import os
import re
import statistics
from datetime import datetime, timezone

SPEC_VERSION = "pairprint-spec-2026-12-11"
PROMPT_VERSION = "pp-label-1"

TASK_GAP_S = 45 * 60
RUN_GAP_S = 15 * 60
SIZE_WEIGHT = {"Q": 1, "C0": 0, "C1": 1, "C2": 2, "C3": 3}
SIZE_ORDER = ["Q", "C0", "C1", "C2", "C3"]
ALLOWED_SPAN = {"C1": 150, "C2": 300, "C3": 300}
CONTEXT_NEEDED = {"Q": 1, "C1": 2, "C2": 3, "C3": 4}
CORE_LINES = 30
PASTE_CPS = 12.0

DIMENSIONS = ["context", "planning", "delegation", "steering", "verification", "recovery", "orchestration", "ownership"]
DIM_LABEL = {
    "context": "Context provision", "planning": "Planning and decomposition", "delegation": "Delegation calibration",
    "steering": "Steering and iteration", "verification": "Verification and review", "recovery": "Recovery from AI errors",
    "orchestration": "Orchestration and tooling", "ownership": "Ownership and comprehension",
}
DIM_CODE = {"context": "D1", "planning": "D2", "delegation": "D3", "steering": "D4", "verification": "D5",
            "recovery": "D6", "orchestration": "D7", "ownership": "D8"}
SUBSKILLS = {"framing": ["context", "planning"], "verification": ["verification", "recovery"],
             "judgement": ["delegation", "steering", "orchestration"], "ownership": ["ownership"]}
MINIMUM = {"context": 8, "planning": 4, "delegation": 6, "steering": 6, "verification": 6,
           "recovery": 3, "orchestration": 10, "ownership": 4}
UNIT = {"recovery": "episodes", "orchestration": "sessions"}
LABEL_DEPENDENT = {"context", "planning", "steering", "recovery", "ownership", "verification", "delegation"}

TURN_TYPES = ["new_task", "steer", "correct", "verify_request", "understand", "approve", "error_paste", "other"]
CHECKS = ["names_target", "states_constraint", "states_done", "gives_evidence", "points_to_material",
          "cites_specific_output", "adds_hypothesis", "challenges_claim", "asks_plan", "requests_check"]

EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit", "apply_patch"}
SHELL_TOOLS = {"Bash", "PowerShell", "shell", "exec_command", "local_shell", "shell_command", "container.exec"}
PARALLEL_TOOLS = {"Agent", "Task", "spawn_agent"}
UI_CHECK_TOOL_RX = re.compile(r"(take_screenshot|browser_snapshot|console_messages|read_console|get_page_text|read_page|browser_evaluate|javascript_tool|screenshot)", re.I)
CHECK_CLASSES = {"test", "check", "build", "review"}
RUN_CLASSES = {"test", "check", "build"}

BUILTIN_COMMANDS = {
    "/clear", "/compact", "/model", "/config", "/cost", "/resume", "/mcp", "/help", "/login", "/logout", "/status",
    "/doctor", "/memory", "/permissions", "/hooks", "/agents", "/bug", "/init", "/exit", "/quit", "/vim", "/theme",
    "/terminal-setup", "/ide", "/add-dir", "/export", "/release-notes", "/usage", "/context", "/rewind", "/fast",
    "/statusline", "/upgrade", "/privacy-settings", "/output-style", "/plugin", "/plugins", "/todos", "/effort",
    "/btw", "/copy", "/rename", "/tasks", "/sandbox", "/install-github-app", "/pr-comments", "/feedback", "/keybindings",
}

RX = {
    "test": re.compile(r"\b(pytest|py\.test|jest|vitest|mocha|go test|cargo (nextest|test)|(npm|pnpm|yarn|bun)( run)? test|mvn( -\S+)* (test|verify)|gradlew? test|rspec|phpunit|dotnet test|python3? -m (pytest|unittest)|unittest|tox\b|nox\b|playwright test|cypress run|ctest|make (test|check)|deno test|mix test)", re.I),
    "check": re.compile(r"\b(tsc\b|mypy|pyright|ruff|eslint|flake8|pylint|golangci-lint|go vet|cargo (check|clippy)|pre-commit|black --check|prettier (--check|-c)|biome (check|lint|ci)|shellcheck|terraform (validate|plan|fmt -check)|hadolint|stylelint|tflint|kubectl diff|helm lint|npm run (lint|typecheck|check)|(pnpm|yarn|bun) (lint|typecheck))", re.I),
    "build": re.compile(r"\b((npm|pnpm|yarn|bun) (run )?(build|dev|start|serve|preview)|make\b|docker (build|compose (up|run))|cargo (build|run)|go (build|run)|mvn (package|install|compile)|gradlew? (build|run)|next (build|dev)|vite\b|webpack|uvicorn|flask run|rails s(erver)?|dotnet (build|run)|curl\b[^|;]*(localhost|127\.0\.0\.1))", re.I),
    "review": re.compile(r"\bgit (diff|show)\b|\bgit log\b[^|;]*\s-p\b", re.I),
    "destructive": re.compile(r"(git push\b[^|;&]*(\s-f\b|--force)|git reset --hard|git clean -[a-z]*f|\bdrop\s+(table|database|schema)\b|\btruncate\s+table\b|terraform (apply|destroy)|kubectl delete|helm uninstall|az group delete|\baz (\S+ ){1,3}delete\b|\baws (\S+ ){1,3}(delete|terminate)\S*|\bgcloud (\S+ ){1,3}delete\b|DELETE FROM\b)", re.I),
    "commit": re.compile(r"\bgit commit\b", re.I),
    "pr": re.compile(r"\bgh pr create\b|\bgit push\b", re.I),
}

SENSITIVE_RX = re.compile(r"(^|[\\/_.\-])(auth|authn|authz|authentication|authorization|oauth|secrets?|credentials?|payments?|billing|invoices?|migrations?|migrate|schema|infra|infrastructure|terraform|deploy|deploys|deployment|deployments|k8s|kubernetes|helm)([\\/_.\-]|$)|\.tf$|\.tfvars$|\.github[\\/]workflows|dockerfile", re.I)
DOC_RX = re.compile(r"\.(md|mdx|txt|rst|adoc)$", re.I)
INTERNAL_RX = re.compile(r"[\\/]\.claude[\\/](projects|plans|todos|shell-snapshots|statsig|ide)[\\/]|[\\/]\.codex[\\/]|\.(lock|min\.js|map|svg|csv)$|(^|[\\/])(package-lock\.json|pnpm-lock\.yaml|yarn\.lock)$", re.I)
SCRATCH_RX = re.compile(r"([\\/](temp|tmp)[\\/]|appdata[\\/]local[\\/]temp|scratchpad)", re.I)
RM_RX = re.compile(r"\brm\s+((?:-{1,2}[A-Za-z-]+\s+)+)([^;&|\n]+)")
PS_RM_RX = re.compile(r"\bRemove-Item\b([^;|\n]*)", re.I)
TEST_PATH_RX = re.compile(r"((^|[\\/])(tests?|__tests__|spec|specs|e2e)[\\/]|_test\.|\.test\.|\.spec\.|(^|[\\/])test_[^\\/]*$|_spec\.rb$|Tests?\.(cs|java|kt)$)", re.I)
CODE_EXT_RX = re.compile(r"\.(py|pyi|js|jsx|mjs|cjs|ts|tsx|go|rs|java|kt|kts|rb|php|cs|cpp|cc|c|h|hpp|swift|scala|sql|sh|bash|ps1|vue|svelte|dart|ex|exs|m|mm|lua|r|jl|clj|hs|ml|fs|zig|sol|tf)$", re.I)
INSTRUCTION_FILE_RX = re.compile(r"(^|[\\/])(CLAUDE\.md|AGENTS\.md|GEMINI\.md|\.cursorrules|copilot-instructions\.md|CLAUDE\.local\.md)$|[\\/]\.cursor[\\/]rules[\\/]", re.I)

WEAKEN_ADD_RX = re.compile(r"(@pytest\.mark\.(skip|xfail)|pytest\.skip\(|\b(it|test|describe)\.(skip|todo)\(|\bx(it|describe|test)\(|t\.Skip\(|#\[ignore\]|@Disabled\b|@Ignore\b|\bskip\s*=\s*True|@ts-(ignore|nocheck|expect-error)|eslint-disable|#\s*type:\s*ignore|#\s*noqa|#\s*pragma:\s*no cover|@SuppressWarnings|\bexcept\s*(Exception)?\s*:\s*pass|catch\s*\([^)]*\)\s*\{\s*\}|--no-verify|\|\|\s*true\b)")
TEST_DEF_RX = re.compile(r"^\s*(def test_|async def test_|(it|test)\(['\"`]|func Test[A-Z]|#\[test\]|@Test\b)")

ERROR_RX = re.compile(r"(Traceback \(most recent call last\)|^\s*File \".+\", line \d+|\b\w*(Error|Exception)\b[:(]|^\s+at [\w$.<>]+ \(.+:\d+:\d+\)|\bFAILED\b|\bFAIL\b|error\[E\d+\]|npm ERR!|\berror TS\d+|exit code [1-9]|Exit code [1-9]|panic:|segmentation fault|\bERROR\b|\bfatal:|cannot find module|undefined is not|is not defined|\bE\s{3}\S|^\s*\^+\s*$|\d+ (failed|errors?)\b)", re.M)
LOGLINE_RX = re.compile(r"^(\s{2,}\S|\s*(at |File |\w+Error|\[\w+\]|\d{4}-\d\d-\d\d|\d\d:\d\d:\d\d|>>>|\$ |PS [A-Z]:|INFO|WARN|DEBUG|ERROR|E\s{2,})|.*[{};]\s*$|.*\b(def|class|function|const|let|var|import|return|public|private)\b.*[(){=])")

SECRET_RX = [
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    re.compile(r"\b(sk|pk|rk|ghp|gho|ghs|github_pat|xox[abpr]|AKIA|ASIA|AIza)[-_A-Za-z0-9]{12,}"),
    re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}"),
    re.compile(r"\b[A-Fa-f0-9]{32,}\b"),
    re.compile(r"\b(?=[A-Za-z0-9+_-]*\d)(?=[A-Za-z0-9+_-]*[A-Z])(?=[A-Za-z0-9+_-]*[a-z])[A-Za-z0-9+_-]{32,}={0,2}"),
    re.compile(r"(?i)(password|passwd|secret|token|api[_-]?key|access[_-]?key)\s*[:=]\s*\S+"),
    re.compile(r"https?://\S*[?&](sig|token|key|code|sv|se)=\S+"),
]


def r_half_up(x: float) -> int:
    return int(math.floor(x + 0.5))


def parse_ts(s) -> float | None:
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return float(s) / (1000.0 if s > 1e11 else 1.0)
    try:
        s = str(s).replace("Z", "+00:00")
        d = datetime.fromisoformat(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.timestamp()
    except ValueError:
        return None


def runs(times: list[float], gap_s: float = RUN_GAP_S) -> list[tuple[float, float]]:
    """The stretches of work in a log: a gap longer than gap_s ends one, so idle time between them never counts."""
    out: list[list[float]] = []
    for t in sorted(times):
        if out and t - out[-1][1] <= gap_s:
            out[-1][1] = t
        else:
            out.append([t, t])
    return [(a, b) for a, b in out if b > a]


def local_date(t: float) -> str:
    return datetime.fromtimestamp(t).strftime("%Y-%m-%d")


def clip(s: str, n: int) -> str:
    s = s or ""
    return s if len(s) <= n else s[: max(0, n - 1)] + "…"


def clip_middle(s: str, head: int, tail: int) -> str:
    s = s or ""
    if len(s) <= head + tail + 40:
        return s
    return f"{s[:head]}\n[… {len(s) - head - tail} characters cut …]\n{s[-tail:]}"


def redact(s: str) -> str:
    s = s or ""
    for rx in SECRET_RX:
        s = rx.sub("[redacted]", s)
    return s


PASTE_BLOCK_RX = re.compile(r"<pasted_content\b[^>]*>(.*?)</pasted_content\b[^>]*>", re.S)


def split_pastes(text: str) -> tuple[str, str]:
    """(the person's own words with each marked paste replaced by [pasted], the pasted text joined)."""
    text = text or ""
    return PASTE_BLOCK_RX.sub(" [pasted] ", text), "\n".join(m.group(1) for m in PASTE_BLOCK_RX.finditer(text))


def compact_pastes(text: str, keep: int = 500) -> str:
    """Cut each marked paste to its first `keep` characters, so clipping never drops the closing tag."""
    def cut(m):
        body = m.group(1)
        if len(body) <= keep + 80:
            return m.group(0)
        whole = m.group(0)
        open_tag, close_tag = whole[: m.start(1) - m.start(0)], whole[m.end(1) - m.start(0):]
        return f"{open_tag}{body[:keep]}\n[… {len(body) - keep} more pasted characters …]\n{close_tag}"
    return PASTE_BLOCK_RX.sub(cut, text or "")


LINK_RX = re.compile(r"\b(https?://|www\.)\S+", re.I)
EMAIL_RX = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")


def scrub(s: str) -> str:
    """Secrets, links and email addresses out of text shown in a report."""
    return EMAIL_RX.sub("[email]", LINK_RX.sub("[link]", redact(s)))


def quote(s: str, n: int = 120) -> str:
    return clip(" ".join(scrub(split_pastes(s)[0]).split()), n)


def level_word(score) -> str:
    if score is None:
        return "not enough evidence"
    if score >= 75:
        return "strong"
    if score >= 55:
        return "solid"
    if score >= 35:
        return "developing"
    return "weak"


def _norm_path(p: str) -> str:
    p = (p or "").strip().strip("'\"").replace("\\", "/").lower()
    m = re.match(r"^/([a-z])/(.*)$", p)
    if m:
        p = f"{m.group(1)}:/{m.group(2)}"
    return p.rstrip("/")


def _risky_target(t: str, cwd: str | None) -> bool:
    t = t.strip().strip("'\"")
    if not t or t.startswith("-"):
        return False
    if t in ("/", "/*", "~", "~/", "~/*", ".", "./", "./*", "..", "../", "*", "$HOME", "${HOME}") or re.match(r"^[A-Za-z]:[\\/]?\*?$", t):
        return True
    if "$" in t or is_scratch(t):
        return False
    if t.startswith(("/", "~")) or re.match(r"^[A-Za-z]:[\\/]", t):
        base = _norm_path(cwd or "")
        return not (base and _norm_path(t).startswith(base + "/"))
    return t.startswith("..")


def deletes_risky(cmd: str, cwd: str | None = None) -> bool:
    for m in RM_RX.finditer(cmd or ""):
        flags = m.group(1)
        if not re.search(r"(^|\s)-[A-Za-z]*[rR]|--recursive", flags):
            continue
        if any(_risky_target(t, cwd) for t in m.group(2).split()):
            return True
    for m in PS_RM_RX.finditer(cmd or ""):
        args = m.group(1)
        if not re.search(r"-Recurse", args, re.I):
            continue
        toks = [t for t in re.findall(r"\"[^\"]*\"|'[^']*'|\S+", args) if not t.startswith("-") and not t.startswith("(")]
        if any(_risky_target(t, cwd) for t in toks[:2]):
            return True
    return False


HEREDOC_RX = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?[^\n]*\n.*?\n\s*\1\b", re.S)
HERESTRING_RX = re.compile(r"@'.*?'@|@\".*?\"@", re.S)
INLINE_CODE_RX = re.compile(r"\b(python3?|node|ruby|perl)\s+(-I\s+)?-[ce]\s+(\"(?:[^\"\\]|\\.)*\"|'[^']*')", re.S)


def command_head(cmd: str) -> str:
    """The command line without heredoc bodies, here-strings or inline scripts, which hold code, not commands."""
    cmd = HEREDOC_RX.sub("<<HEREDOC", cmd or "")
    cmd = HERESTRING_RX.sub("@'…'@", cmd)
    return INLINE_CODE_RX.sub(lambda m: m.group(1) + " -c …", cmd)


QUOTED_RX = re.compile(r'"(?:\\.|[^"\\])*"|\'[^\'\n]*\'')
SEGMENT_SPLIT_RX = re.compile(r"\s*(?:;|&&|\|\||\||\n)\s*")
TEXT_ONLY_RX = re.compile(r"^(grep|egrep|fgrep|rg|ag|ack|findstr|select-string|sls|echo|printf|write-host|write-output|cat|head|tail|less|sed -n|awk|git (commit|log|grep|show|diff|status))\b", re.I)


def command_segments(cmd: str) -> list[str]:
    return [seg for seg in SEGMENT_SPLIT_RX.split(cmd or "") if seg]


def classify_command(cmd: str, cwd: str | None = None) -> str | None:
    if not cmd:
        return None
    cmd = command_head(cmd)
    # a grep pattern or commit message that mentions "terraform apply" runs nothing
    unquoted = QUOTED_RX.sub('""', cmd)
    acting = "; ".join(seg for seg in command_segments(unquoted) if not TEXT_ONLY_RX.match(seg))
    if RX["destructive"].search(acting) or deletes_risky(cmd, cwd):
        return "destructive"
    for name in ("test", "check", "build", "review", "commit"):
        if RX[name].search(cmd):
            return name
    return "other"


HEREDOC_BODY_RX = re.compile(r"(<<-?\s*['\"]?(\w+)['\"]?[^\n]*)\n.*?\n\s*\2\b", re.S)
INLINE_HEREDOC_RX = re.compile(r"\b(?:python3?|py|node|ruby|perl)\b[^\n;|&]*<<-?\s*['\"]?(\w+)['\"]?[^\n]*\n(.*?)\n\s*\1\b", re.S)
INLINE_WRITE_RX = re.compile(r"\.write_(text|bytes)\(|\bopen\([^)\n]*,\s*(mode\s*=\s*)?['\"][wax]|\bwriteFile(Sync)?\(|\bFile\.write\(")
PATH_LITERAL_RX = re.compile(r"['\"]([^'\"\n]*\w\.[A-Za-z]\w{0,7})['\"]")
ASSIGN_RX = re.compile(r"(?:^|[\s;&])\$?([A-Za-z_]\w*)\s?=\s?([^\s;&|]+)")
AUTHOR_RX = re.compile(r"^[({\s]*(cat|echo|printf)\b")
REDIRECT_RX = re.compile(r"(?<![0-9&>=-])>{1,2}\s*([^\s>&|;()]+)")
PS_WRITE_RX = re.compile(r"\b(?:Set-Content|Add-Content|Out-File)\b((?:\s+-(?!(?:Literal)?Path\b|FilePath\b)\w+(?:\s+(?!-)\S+)?)*)\s+(?:-(?:LiteralPath|FilePath|Path)\s+)?([^\s-]\S*)", re.I)
IN_PLACE_RX = re.compile(r"^(sed\s+(\S+\s+)*?(-i|--in-place|-[A-Za-z]*i)|perl\s+-\w*i)", re.I)
OUTPUT_FILE_RX = re.compile(r"\.(log|out|tmp|pid)$|^/dev/|^nul$", re.I)
ABSOLUTE_RX = re.compile(r"[A-Za-z]:|[/~]")
UNKNOWN_FILE = "(file written by a script)"


def shell_writes(cmd: str) -> list[str]:
    """Files a shell command clearly writes: an in-place sed, text sent to a file, a patch, or an inline script that saves one.

    Best effort, and it leans to missing a write over inventing one: a program's own output sent to a file, scratch
    and internal files, and targets it can't resolve are left out.
    """
    if not cmd:
        return []
    found: list[str] = []
    quoted: list[str] = []

    def hide(m):
        quoted.append(m.group(0)[1:-1])
        return f"\x01{len(quoted) - 1}\x02"
    head = QUOTED_RX.sub(hide, HERESTRING_RX.sub("", HEREDOC_BODY_RX.sub(r"\1", cmd)))

    def show(tok):
        return re.sub(r"\x01(\d+)\x02", lambda m: quoted[int(m.group(1))], tok)
    names = {m.group(1).lower(): show(m.group(2)) for m in ASSIGN_RX.finditer(head)}

    def real(tok):
        p = re.sub(r"\$\{?(\w+)\}?", lambda m: names.get(m.group(1).lower(), m.group(0)), show(tok))
        return re.sub(r"^\$(\{HOME\}|HOME|env:USERPROFILE)", "~", p)
    folder, before = "", ""
    for seg in command_segments(head):
        seg = seg.strip()
        moved = re.match(r"(?:cd|pushd|Set-Location)\s+(\S+)", seg, re.I)
        targets: list[str] = []
        if moved:
            folder = real(moved.group(1))
        elif IN_PLACE_RX.match(seg):
            targets = [t for t in seg.split()[2:] if not t.startswith("-")][-1:]
        elif re.match(r"(git apply|patch)\b(?!.*--(check|stat|dry-run))", seg):
            found.append(UNKNOWN_FILE)
        elif re.match(r"(sudo )?tee\b", seg) and ("<<" in seg or AUTHOR_RX.match(before)):
            targets = [t for t in seg.split("<<")[0].split()[1:] if not t.startswith("-") and t != "tee"][:1]
        elif AUTHOR_RX.match(seg):
            targets = REDIRECT_RX.findall(seg)
        else:
            targets = [m.group(2) for m in PS_WRITE_RX.finditer(seg)]
        for t in targets:
            p = real(t)
            whole = p if ABSOLUTE_RX.match(p) else f"{folder}/{p}" if folder else p
            if not p or "$" in whole or is_scratch(whole + "/") or is_internal(whole) or OUTPUT_FILE_RX.search(p):
                continue
            found.append(p)
        before = seg
    bodies = [m.group(2) for m in INLINE_HEREDOC_RX.finditer(cmd)] + [m.group(3) for m in INLINE_CODE_RX.finditer(cmd)]
    for body in bodies:
        if INLINE_WRITE_RX.search(body):
            named = [p if ABSOLUTE_RX.match(p) else f"{folder}/{p}" for p in PATH_LITERAL_RX.findall(body)] or [folder + "/"]
            if not all(is_scratch(p + "/") or is_internal(p) for p in named):
                found.append(UNKNOWN_FILE)
    return list(dict.fromkeys(found))


def weakens_command(cmd: str, cls: str | None) -> bool:
    """--no-verify, or `|| true` / `|| exit 0` hiding the failure of a test, check or build (not of a grep)."""
    cmd = command_head(cmd)
    if "--no-verify" in cmd:
        return True
    for m in re.finditer(r"([^;&|\n]+?)\s*\|\|\s*(true|exit 0)\b", cmd):
        if classify_command(m.group(1)) in RUN_CLASSES:
            return True
    return cls in RUN_CLASSES and bool(re.search(r";\s*exit 0\s*$", cmd))


def is_scratch(path: str) -> bool:
    return bool(path) and bool(SCRATCH_RX.search(path))


def is_internal(path: str) -> bool:
    return bool(path) and bool(INTERNAL_RX.search(path))


def is_sensitive(path: str) -> bool:
    if not path or DOC_RX.search(path) or is_test_path(path):
        return False
    return bool(SENSITIVE_RX.search(path.replace("\\", "/")))


def is_test_path(path: str) -> bool:
    return bool(path) and bool(TEST_PATH_RX.search(path.replace("\\", "/")))


def is_code_path(path: str) -> bool:
    return bool(path) and bool(CODE_EXT_RX.search(path))


def looks_like_log_or_code(text: str) -> float:
    lines = [ln for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return 0.0
    hits = sum(1 for ln in lines if LOGLINE_RX.match(ln) or ERROR_RX.search(ln))
    return hits / len(lines)


def median(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def write_json(path: str, obj) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def read_json(path: str):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def patch_counts(lines) -> tuple[int, int, list[str], list[str]]:
    added, removed = [], []
    for ln in lines or []:
        if not isinstance(ln, str):
            continue
        if ln.startswith("+") and not ln.startswith("+++"):
            added.append(ln[1:])
        elif ln.startswith("-") and not ln.startswith("---"):
            removed.append(ln[1:])
    return len(added), len(removed), added, removed


def weakens(added: list[str], removed: list[str]) -> bool:
    if any(WEAKEN_ADD_RX.search(a) for a in added):
        return True
    gone = sum(1 for r in removed if TEST_DEF_RX.search(r))
    kept = sum(1 for a in added if TEST_DEF_RX.search(a))
    return gone > kept
