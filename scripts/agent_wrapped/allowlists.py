"""Map raw names from the logs onto the contract's allowlists, so nothing outside them can leave the machine."""
from __future__ import annotations

import json
import os
import re

from .engine.pp_common import command_head, command_segments, split_pastes

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name: str) -> dict:
    with open(os.path.join(HERE, "contract", name), encoding="utf-8") as fh:
        return json.load(fh)


ALLOW = _load("allowlists.json")
TYPES = _load("types.json")

MODEL_SLUG_RX = re.compile(ALLOW["models"]["slug_pattern"])
EXT_TO_LANGUAGE = {ext: lang for lang, spec in ALLOW["languages"].items() for ext in spec["ext"]}
NAME_TO_LANGUAGE = {n: lang for lang, spec in ALLOW["languages"].items() for n in spec.get("names", [])}
COMMANDS = {c.lower(): c for c in ALLOW["commands"]}
OPENERS = set(ALLOW["openers"])
NOT_PROGRAMMING = set(ALLOW["not_programming"])


def model_slug(raw: str | None) -> str:
    """claude-opus-5-5 -> opus-5.5, gpt-5.1-codex -> gpt-5.1-codex, anything unknown -> other."""
    m = (raw or "").strip().lower()
    if not m:
        return "other"
    m = m.split("/")[-1]
    m = re.sub(r"^((us|eu|apac|global)\.)?anthropic\.", "", m)
    m = re.sub(r"\[1m\]$", "", m)
    m = re.sub(r"(-v\d+(:\d+)?|@\d+|-\d{8}|-latest)$", "", m)
    slug = None
    r = re.match(r"^claude-(opus|sonnet|haiku|fable)-(\d{1,2})(?:[-.](\d{1,2}))?(?=-|$)", m)
    if r:
        slug = f"{r.group(1)}-{r.group(2)}" + (f".{r.group(3)}" if r.group(3) else "")
    # older ids put the version first; Cursor writes claude-4.5-sonnet with a dot
    r = None if slug else re.match(r"^claude-(\d)(?:[-.](\d))?-(opus|sonnet|haiku)", m)
    if r:
        slug = f"{r.group(3)}-{r.group(1)}" + (f".{r.group(2)}" if r.group(2) else "")
    r = None if slug else re.match(r"^gpt-(\d{1,2}(?:\.\d{1,2})?)(?:-(codex-mini|codex-max|codex|mini|nano|pro))?(?=-|$)", m)
    if r:
        slug = f"gpt-{r.group(1)}" + (f"-{r.group(2)}" if r.group(2) else "")
    r = None if slug else re.match(r"^o(\d)(?:-(mini|pro))?(?=-|$)", m)
    if r:
        slug = f"o-{r.group(1)}" + (f"-{r.group(2)}" if r.group(2) else "")
    r = None if slug else re.match(r"^gemini-(\d{1,2}(?:\.\d{1,2})?)-(flash-lite|flash|pro)", m)
    if r:
        slug = f"gemini-{r.group(1)}-{r.group(2)}"
    r = None if slug else re.match(r"^grok-code-fast(?:-(\d{1,2}))?", m)
    if r:
        slug = f"grok-{r.group(1) or 1}-code-fast"
    r = None if slug else re.match(r"^grok-(\d{1,2}(?:\.\d{1,2})?)(?:-(fast|mini))?(?=-|$)", m)
    if r:
        slug = f"grok-{r.group(1)}" + (f"-{r.group(2)}" if r.group(2) else "")
    r = None if slug else re.match(r"^(composer|glm|mistral|llama)-(\d{1,2}(?:\.\d{1,2})?)", m)
    if r:
        slug = f"{r.group(1)}-{r.group(2)}"
    r = None if slug else re.match(r"^deepseek-(?:v|r)(\d{1,2}(?:\.\d{1,2})?)", m)
    if r:
        slug = f"deepseek-{r.group(1)}"
    r = None if slug else re.match(r"^qwen(\d{1,2}(?:\.\d{1,2})?)(?:-(coder))?", m)
    if r:
        slug = f"qwen-{r.group(1)}" + (f"-{r.group(2)}" if r.group(2) else "")
    r = None if slug else re.match(r"^kimi-k(\d{1,2}(?:\.\d{1,2})?)", m)
    if r:
        slug = f"kimi-{r.group(1)}"
    return slug if slug and MODEL_SLUG_RX.match(slug) else "other"


def model_label(slug: str) -> str:
    """The display name, for the local preview only; the server makes its own from the slug."""
    if slug == "other":
        return "Other models"
    fams, vars_ = ALLOW["models"]["family_labels"], ALLOW["models"]["variant_labels"]
    r = re.match(r"^([a-z]+)-(\d{1,2}(?:\.\d{1,2})?)(?:-(.+))?$", slug)
    if not r:
        return slug
    fam, ver, var = r.groups()
    head = f"{fams[fam]}{ver}" if fam in ("gpt", "o", "glm") else f"{fams[fam]} {ver}"
    return f"{head} {vars_[var]}" if var else head


def language_of(path: str | None) -> str | None:
    """The language of a file the agent edited, by extension; None for files without one we know."""
    if not path:
        return None
    base = re.split(r"[\\/]", path.strip().strip("'\""))[-1].lower()
    if base in NAME_TO_LANGUAGE:
        return NAME_TO_LANGUAGE[base]
    if base.startswith("dockerfile"):
        return "dockerfile"
    if "." not in base:
        return None
    return EXT_TO_LANGUAGE.get(base.rsplit(".", 1)[1], "other")


SKIP_WORDS = {"sudo", "time", "env", "nohup", "exec", "command", "&", "builtin", "noglob", "do", "then", "else", "elif", "{", "("}
CD_WORDS = {"cd", "pushd", "set-location", "sl"}
# loop and branch headers name no program; the command inside them (after do/then) is the one that ran
CONTROL_WORDS = {"for", "while", "until", "if", "foreach", "select", "case", "done", "fi", "esac", "}", ")", "end"}


def command_of(cmd: str | None) -> str | None:
    """The program a shell command ran, by its first word; `cd x && npm test` counts as npm."""
    if not cmd:
        return None
    segs = [s for s in command_segments(command_head(cmd)) if s.strip()]
    first = None
    for seg in segs:
        toks = seg.strip().split()
        while toks and (re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", toks[0]) or toks[0] in SKIP_WORDS):
            toks.pop(0)
        if not toks or toks[0].lower() in CONTROL_WORDS:
            continue
        word = re.split(r"[\\/]", toks[0].strip("'\"()&{}"))[-1]
        word = re.sub(r"\.(exe|cmd|bat|ps1)$", "", word, flags=re.I)
        if not word:
            continue
        if first is None:
            first = word
        if word.lower() in CD_WORDS:
            continue
        return COMMANDS.get(word.lower(), "other")
    return COMMANDS.get(first.lower(), "other") if first else None


TOOL_KINDS = [
    (re.compile(r"^mcp__(claude-in-chrome|claude_in_chrome|playwright|puppeteer|chrome|browser|Claude_Browser)", re.I), "browser"),
    (re.compile(r"^mcp__", re.I), "mcp"),
    (re.compile(r"^(Bash|PowerShell|shell|exec_command|local_shell|shell_command|container\.exec|run_shell_command|run_terminal_cmd|run_terminal_command_v2|run_command|BashOutput|KillShell|write_stdin)$", re.I), "shell"),
    (re.compile(r"^(Read|read_file|read_file_v2|read_many_files|view|view_image|view_file|ReadFile)$", re.I), "read"),
    (re.compile(r"^(Edit|MultiEdit|apply_patch|replace|edit_file|edit_file_v2|search_replace|str_replace|smart_edit|replace_file_content|multi_replace_file_content)$", re.I), "edit"),
    (re.compile(r"^(Write|write_file|write_to_file|create_file|WriteFile)$", re.I), "write"),
    (re.compile(r"^(Grep|Glob|search_file_content|grep_search|codebase_search|file_search|ripgrep_search|glob_file_search|glob|ToolSearch|find)$", re.I), "search"),
    (re.compile(r"^(LS|list_dir|list_directory|ls|list)$", re.I), "list"),
    (re.compile(r"^(Agent|Task|spawn_agent|delegate|invoke_agent|Workflow)$", re.I), "agent"),
    (re.compile(r"^(WebFetch|web_fetch|fetch)$", re.I), "web_fetch"),
    (re.compile(r"^(WebSearch|web_search|google_web_search|search_web|codesearch)$", re.I), "web_search"),
    (re.compile(r"^(TodoWrite|TodoRead|TaskCreate|TaskUpdate|TaskList|update_plan|write_todos|todo_write)$", re.I), "todo"),
    (re.compile(r"^(ExitPlanMode|EnterPlanMode|exit_plan_mode|enter_plan_mode|plan_exit|plan_enter)$", re.I), "plan"),
    (re.compile(r"^(AskUserQuestion|ask_user|request_user_input|question)$", re.I), "ask"),
    (re.compile(r"^(Skill|activate_skill)$", re.I), "skill"),
    (re.compile(r"^(NotebookEdit|NotebookRead|edit_notebook)$", re.I), "notebook"),
    (re.compile(r"(take_screenshot|browser_|screenshot|read_page|get_page_text|javascript_tool|console_messages)", re.I), "browser"),
]


def tool_kind(name: str | None) -> str:
    for rx, kind in TOOL_KINDS:
        if rx.search(name or ""):
            return kind
    return "other"


WORD_RX = re.compile(r"[A-Za-z][A-Za-z']*")


def own_text(text: str | None) -> str:
    """The person's own words, with marked pastes taken out."""
    return split_pastes(text or "")[0].replace(" [pasted] ", " ").strip()


def first_word(text: str | None) -> str | None:
    m = WORD_RX.search(own_text(text)[:200])
    return m.group(0).lower().replace("'", "") if m else None


def opener(text: str | None) -> str | None:
    """The prompt's first word when it is on the allowlist, so an uploaded word can never be a name or a secret."""
    w = first_word(text)
    return w if w in OPENERS else None


# Japanese and Chinese, then Thai, Lao, Burmese and Khmer: they put no spaces between words, and a word takes about this
# many characters.
UNSPACED = ((re.compile("[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]"), 2), (re.compile("[\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff]"), 5))


def words_in(text: str) -> int:
    """How many words: those between spaces, and an estimate from the characters of a script that has no spaces."""
    words, rest = 0, text
    for rx, length in UNSPACED:
        rest, n = rx.subn(" ", rest)
        words += -(-n // length)
    return words + sum(1 for w in rest.split() if any(c.isalnum() for c in w)) if words else len(text.split())


def word_count(text: str | None) -> int:
    return words_in(own_text(text))
