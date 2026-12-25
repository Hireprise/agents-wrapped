"""What an agent changed on disk, however it did it: an edit tool, a patch inside a command, or a shell command that writes files.

A missed edit makes a building task look like a question, so every reader goes through here. Shell writes are read
conservatively: one whose target can't be worked out, or that lands in a temp folder or a log, is left out.
"""
from __future__ import annotations

import posixpath
import re
from collections import Counter

from .pp_common import (CODE_EXT_RX, EDIT_TOOLS, INSTRUCTION_FILE_RX, command_head, is_internal, is_scratch,
                       is_sensitive)

PATCH_RX = re.compile(r"\*\*\* Begin Patch.*?\*\*\* End Patch", re.S)
QUOTED_LINE_RX = re.compile(r"""^\s*["'`]?(.*?)["'`],?\s*$""")

TOKEN = r"(?:\"[^\"\n]+\"|'[^'\n]+'|[^\s;&|<>\"'()]+)"
# Everything up to the end of one command, with separators inside quotes left alone.
ARGS = r"((?:\"(?:\\.|[^\"\\])*\"|'[^']*'|[^\"'|;&\n])*)"
TOKEN_RX = re.compile(TOKEN)
ASSIGN_RX = re.compile(rf"(?:^|[;&\n]|\bexport\s)\s*\$?(\w+)\s*=\s*({TOKEN})")
CD_RX = re.compile(rf"(?:^|[;&|(\n])\s*(?:cd|pushd|Set-Location)\s+({TOKEN})", re.I)
REDIRECT_RX = re.compile(rf"(?<![\d&>=-])>>?\s*({TOKEN})")
TEE_RX = re.compile(rf"\btee\s+(?:-a\s+)?({TOKEN})")
HEREDOC_WRITE_RX = re.compile(r"(?:^|[;&|\n(])\s*((?:cat|tee)\b[^\n]*<<-?\s*['\"]?(\w+)['\"]?[^\n]*)\n(.*?)\n[ \t]*\2\b", re.S)
ECHO_RX = re.compile(rf"\b(?:echo|printf)\s(?:\"(?:\\.|[^\"\\])*\"|'[^']*'|[^\"'>|;&\n])*(?<![\d&])>>?\s*({TOKEN})")
IN_PLACE_RX = re.compile(rf"\b(?:sed|perl)\s{ARGS}")
PS_WRITE_RX = re.compile(rf"\b(?:Set-Content|Add-Content|Out-File)\b{ARGS}|WriteAllText\(\s*({TOKEN})", re.I)
PS_PATH_RX = re.compile(rf"-(?:LiteralPath|FilePath|Path)\s+({TOKEN})", re.I)
PS_OPTION_RX = re.compile(rf"-(?:Encoding|Width|Value|Delimiter|Stream)\s+{TOKEN}", re.I)
ECHO_TEE_RX = re.compile(rf"\b(?:echo|printf)\s{ARGS}\|\s*(?:sudo\s+)?tee\s+(?:-a\s+)?({TOKEN})")
APPLY_RX = re.compile(r"(?:^|[;&|\n(])\s*(?:git\s+(?:-C\s+\S+\s+)?apply|patch\s+-p\d)\b(?![^;&|\n]*--(?:check|stat|numstat|summary|dry-run|cached))")
HERESTRING_BODY_RX = re.compile(r"@(['\"])\r?\n(.*?)\r?\n\1@", re.S)

SCRIPT_RX = re.compile(r"\b(?:python[\d.]*|py|node|bun|deno|ruby)\b[^\n]*(?:<<|\s-[ce]\s|@['\"])")
SCRIPT_WRITE_RX = re.compile(r"\bwrite_text\(|\bopen\([^)\n]*,\s*(?:mode\s*=\s*)?['\"][wa]\+?['\"]|\bwriteFile(?:Sync)?\(|\bFile\.write\(")
SCRIPT_CHANGE_RX = re.compile(r"\.replace(?:All)?\(|\bre\.subn?\(|\.gsub\(")
PATH_LITERAL = r"r?['\"]([^'\"\n]{1,200}\.\w{1,10})['\"]"
SCRIPT_PATH_RX = re.compile(rf"(?:\bopen\(|\bPath\(|File(?:Sync)?\(|=|\bin\s*[\[(])\s*{PATH_LITERAL}")
SCRIPT_NEW_FILE_RX = re.compile(rf"\bPath\(\s*{PATH_LITERAL}\s*\)\.write_text\(|\bopen\(\s*{PATH_LITERAL}\s*,\s*['\"][wa]|\bwriteFile(?:Sync)?\(\s*{PATH_LITERAL}")

FILE_RX = re.compile(r"(?:\.\w{1,10}|[\\/](?:Dockerfile|Makefile|\.env\S*|\.gitignore))$")
NOT_WORK_RX = re.compile(r"\.(?:log|out|err|tmp|pid|bak|diff|patch)$", re.I)
SOURCE_RX = re.compile(r"\.(?:css|scss|sass|less|html?|md|mdx)$", re.I)
CONFIG_RX = re.compile(r"\.(?:json|ya?ml|toml|ini|cfg)$", re.I)


def is_edit(ev: dict) -> bool:
    """An edit that reached the disk. A patch the agent's own log says was applied counts even if a later step failed."""
    return (ev.get("k") == "tool" and (ev.get("name") in EDIT_TOOLS or bool(ev.get("wrote"))) and not ev.get("rejected")
            and (not ev.get("err") or bool(ev.get("applied"))) and not ev.get("scratch"))


def line_change(old: str, new: str) -> tuple[int, int, list[str], list[str]]:
    """Lines added and removed between two texts. It ignores moved lines, which a full diff is too slow to find in big files."""
    before, after = Counter((old or "").splitlines()), Counter((new or "").splitlines())
    added, removed = list((after - before).elements()), list((before - after).elements())
    return len(added), len(removed), added, removed


def find_patch(text: str) -> str:
    """The patches inside a shell command or a script, as plain lines: scripts hold them as one escaped string or a list of lines."""
    out = []
    for m in PATCH_RX.finditer(text or ""):
        patch = m.group(0)
        lines = patch.splitlines()
        if len(lines) == 1:
            lines = patch.replace("\\r\\n", "\\n").split("\\n")
        elif re.match(r"^\s*[\"'`]\*\*\* ", lines[1]):
            lines = [QUOTED_LINE_RX.sub(r"\1", ln) for ln in lines]
        out += lines
    return "\n".join(out)


def without_patches(text: str) -> str:
    return PATCH_RX.sub("", text or "")


def _unquote(tok: str) -> str:
    return tok.strip().strip("'\"")


class _Places:
    """Where a command's file names point: its own variables, the folder it moved to, then the session's folder."""

    def __init__(self, cmd: str, cwd: str | None):
        self.cwd = (cwd or "").replace("\\", "/")
        self.names = {m.group(1): _unquote(m.group(2)) for m in ASSIGN_RX.finditer(cmd)}
        self.moves = [(m.start(), _unquote(m.group(1))) for m in CD_RX.finditer(cmd)]

    def _expand(self, path: str) -> str | None:
        for _ in range(3):
            path = re.sub(r"\$\{?(\w+)\}?", lambda m: self.names.get(m.group(1), m.group(0)), path)
        return None if re.search(r"[$`*?]|://", path) else re.sub(r"/{2,}", "/", path.replace("\\", "/"))

    def _join(self, folder: str, path: str) -> str:
        if re.match(r"^([A-Za-z]:|/|~)", path):
            return re.sub(r"^/([A-Za-z])/", r"\1:/", path) if re.match(r"^[A-Za-z]:", self.cwd) else path
        return folder.rstrip("/") + "/" + re.sub(r"^(\./)+", "", path) if folder else path

    def file(self, tok: str, at: int) -> str | None:
        """The file a write lands in, or None when it can't be told or isn't work: a temp file, a log, a device."""
        path = self._expand(_unquote(tok))
        if not path or path.startswith(("/dev/", "&")):
            return None
        folder = self.cwd
        for start, move in self.moves:
            if start <= at:
                move = self._expand(move)
                if move is None:
                    folder = None
                    continue
                folder = self._join(folder or "", move)
        if folder is None and not re.match(r"^([A-Za-z]:|/|~)", path):
            return None
        path = posixpath.normpath(self._join(folder or "", path))
        if not FILE_RX.search(path) or NOT_WORK_RX.search(path) or is_scratch(path) or is_internal(path):
            return None
        return path


def shell_writes(cmd: str, cwd: str | None = None) -> dict | None:
    """The files a shell command wrote and the lines it added, or None. Lines are left unknown when the command doesn't show them."""
    cmd = without_patches(cmd)
    if not cmd.strip():
        return None
    places, files, added, unknown = _Places(command_head(cmd), cwd), [], 0, False

    def note(path: str | None, lines: int | None) -> None:
        nonlocal added, unknown
        if path:
            files.append(path)
            added += lines or 0
            unknown = unknown or lines is None

    head = command_head(cmd)
    for m in HEREDOC_WRITE_RX.finditer(cmd):
        target = REDIRECT_RX.search(m.group(1)) or TEE_RX.search(m.group(1))
        if target:
            at = len(command_head(cmd[:m.start(1)]))
            note(places.file(target.group(1), at), len(m.group(3).splitlines()))
    for m in ECHO_RX.finditer(head):
        note(places.file(m.group(1), m.start()), 1)
    for m in ECHO_TEE_RX.finditer(head):
        note(places.file(m.group(2), m.start()), 1)
    # which files a saved patch changes isn't in the command, only that it changes some here
    applied = any(places.file("patched.py", m.start()) for m in APPLY_RX.finditer(head))
    for m in IN_PLACE_RX.finditer(head):
        toks = TOKEN_RX.findall(m.group(1))
        if any(re.match(r"^-[A-Za-z]*i|^--in-place", t) for t in toks):
            for t in [t for t in toks if not t.startswith("-")][1:]:
                if not re.match(r"^['\"]?[sy][/|#,]", t):
                    note(places.file(t, m.start()), None)
    body = HERESTRING_BODY_RX.search(cmd)
    for m in PS_WRITE_RX.finditer(head):
        args = m.group(1) or ""
        named = PS_PATH_RX.search(args)
        toks = [m.group(2) or named.group(1)] if m.group(2) or named else [
            t for t in TOKEN_RX.findall(PS_OPTION_RX.sub(" ", args)) if not t.startswith("-")]
        note(places.file(toks[0], m.start()) if toks else None, len(body.group(2).splitlines()) if body else None)
    if SCRIPT_RX.search(cmd) and SCRIPT_WRITE_RX.search(cmd):
        found = [next(g for g in m.groups() if g) for m in SCRIPT_NEW_FILE_RX.finditer(cmd)]
        found = [p for p in found if CODE_EXT_RX.search(p) or SOURCE_RX.search(p)]
        if SCRIPT_CHANGE_RX.search(cmd):
            found += [p for p in (m.group(1) for m in SCRIPT_PATH_RX.finditer(cmd)) if CODE_EXT_RX.search(p) or SOURCE_RX.search(p) or CONFIG_RX.search(p)]
        for p in dict.fromkeys(found):
            note(places.file(p, len(head)), None)
    if not files and not applied:
        return None
    files = list(dict.fromkeys(files))
    return {"add": added, "files": files, "file": files[0] if files else "", "edit_no_lines": unknown or applied,
            "sensitive": any(is_sensitive(f) for f in files), "instr": any(INSTRUCTION_FILE_RX.search(f) for f in files)}


def note_shell_writes(ev: dict, cmd: str, cwd: str | None = None) -> None:
    """Mark a shell call that wrote files as an edit too; it stays a command, so a test it also runs still counts as a check."""
    got = shell_writes(cmd, cwd)
    if got:
        ev.update(got, wrote=True)
