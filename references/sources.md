# Where each agent keeps its logs, and what the reader takes

Every reader opens files read-only. SQLite databases are copied to a temp folder first, together with their write-ahead log, so a running app is never locked or changed.

How sure each reader is:
- **Solid:** checked against the tool's source or real logs.
- **Experimental:** written from the format other open-source parsers read, and tested only on made-up logs.

## Claude Code: solid

| | |
|---|---|
| Logs | `~/.claude/projects/<project>/<session>.jsonl`, with subagents in `<session>/subagents/*.jsonl`. `CLAUDE_CONFIG_DIR` moves it; `--claude-dir` overrides. |
| Prompts | Pairprint's reader (`pp_claude.py`): typed prompts, queued prompts, slash commands. Sessions whose `entrypoint` starts with `sdk` are scripts and don't count. |
| Model, tokens | `message.model` and `message.usage` on assistant lines. Each reply is split across lines that share `message.id`: keep one per id, at its largest usage. |
| Lines | `toolUseResult.structuredPatch` for edits, and `toolUseResult.content` when `type` is `create`. |
| Surface | `entrypoint`: `cli` is Terminal, `claude-vscode` is VS Code, `claude-desktop` is Desktop app. |
| Lifetime | `~/.claude.json`: `firstStartTime`, `numStartups`, `projects` (every folder ever opened). |
| Keeps | `cleanupPeriodDays` in `~/.claude/settings.json`, 30 days by default. |

## Codex CLI: solid (format from the `openai/codex` source)

| | |
|---|---|
| Logs | `$CODEX_HOME` or `~/.codex`, in `sessions/YYYY/MM/DD/rollout-*.jsonl` and `archived_sessions/`. `--codex-dir` overrides. Rollouts older than 7 days may be stored as `.jsonl.zst` when compression is turned on; those are skipped. |
| Prompts | `event_msg` → `user_message` (only what was typed). `response_item` user messages also hold injected text, so they are used only when no `user_message` exists. |
| Model | `turn_context.model`, or `token_usage_record.model`. |
| Tokens | `token_usage_record.usage`, one per `response_id`, in newer builds. Older builds keep only the cumulative `token_count.info.total_token_usage`, so the reader takes the last one. `input_tokens` includes `cached_input_tokens`, so the cached part is split out. |
| Lines | `apply_patch` (a `custom_tool_call` or `function_call`): `+` and `-` lines of the patch. |
| Surface | `session_meta.source`: `cli`, `vscode`, `exec` (a script), `mcp` (a script), or `{"subagent": …}`, whose usage counts but whose prompts don't. |
| Keeps | Everything, until the person deletes it. |

## Gemini CLI: solid (format from the `google-gemini/gemini-cli` source)

| | |
|---|---|
| Logs | `$GEMINI_CLI_HOME/.gemini` or `~/.gemini`: `tmp/<project>/chats/session-*.jsonl`, plus `session-*.json` from v0.38 and earlier, and subagents in `chats/<parentSessionId>/`. `--gemini-dir` (the `tmp` folder) overrides. |
| Replay | Keep the last line for each message `id`. `{"$rewindTo": id}` drops that message and everything after it. `$set` updates the metadata. |
| Prompts | `type: "user"` messages with no `functionResponse` part (tool results are stored as user messages), skipping `?`, `<session_context>` and `<hook_context>`. `displayContent` is preferred when present. |
| Model, tokens | `model` and `tokens` on `type: "gemini"` messages. `input` includes `cached`; `thoughts` counts as output. |
| Lines | `replace`: a line diff of `old_string` and `new_string`. `write_file`: lines of `content`. |
| Project | `~/.gemini/projects.json` (folder → slug), or `tmp/<slug>/.project_root`. |
| Keeps | `general.sessionRetention`, 30 days by default. Free tiers lost access on 18 June 2026, so only paid and enterprise users still write logs. |

## Antigravity CLI (`agy`): experimental

| | |
|---|---|
| Logs | `~/.gemini/antigravity-cli/brain/<conversation>/.system_generated/logs/transcript_full.jsonl`. `transcript.jsonl` is the fallback; it is rewritten when the conversation is compacted. `--antigravity-dir` overrides. |
| Prompts | Steps with `type: USER_INPUT` and `source: USER_EXPLICIT`, taking the text inside `<USER_REQUEST>`. |
| Tokens | `input_tokens`, `cache_read_tokens` and `output_tokens` on `PLANNER_RESPONSE` steps. |
| Model | **Not logged** in the transcript (it sits in a protobuf database), so Antigravity adds tokens but no model. |
| Tools | `tool_calls[].args` values are JSON-encoded strings. `run_command` (`CommandLine`) is a shell command; `write_to_file` and `replace_file_content` are edits. |
| Project | `history.jsonl` maps `conversationId` → `workspace`. |
| Not read | The Antigravity IDE and desktop app (`~/.gemini/antigravity-ide/`, `~/.gemini/antigravity/`) store conversations as protobuf. |

## Cursor: experimental

| | |
|---|---|
| Logs | `state.vscdb` in Cursor's `User/globalStorage`:<br>Windows `%APPDATA%\Cursor\User\globalStorage\`<br>macOS `~/Library/Application Support/Cursor/User/globalStorage/`<br>Linux `~/.config/Cursor/User/globalStorage/` |
| Read | Table `cursorDiskKV`: `composerData:<id>` holds the chat and its bubble order (`fullConversationHeadersOnly`), and `bubbleId:<composer>:<bubble>` holds each message. |
| Prompts | Bubbles with `type: 1`, taking the text inside `<user_query>` when present. |
| Model | `modelInfo.modelName` on `type: 2` bubbles. |
| Tokens | **Not usable**: current builds leave `tokenCount` at zero. Exact usage is only in Cursor's online dashboard, so the tokens card falls back to prompts. |
| Project | `workspaceStorage/<hash>/workspace.json` (`folder`), plus that workspace's own `state.vscdb` (`composer.composerData`), which lists its chats. |
| Notes | Cursor became **Grok Build** on 30 Nov 2026. Version 3.32+ moved chats into a new Agents window, and on macOS 3.33.23 writes to `~/.grok/agent-host-daemon/`; neither is read yet. |

## Grok Build (the former Cursor CLI): experimental

| | |
|---|---|
| Logs | `$GROK_HOME` or `~/.grok`, in `agent-host/sessions/<id>/`: `meta.json` (`origin`, `workspacePaths`) and `usage.json` (`turns[]`). |
| Prompts | The prompt text lives in an undocumented SQLite file (`session.sqlite`), so each turn counts as one prompt with no words. Clock, streak and prompt counts work; word facts skip Grok Build. |
| Model, tokens | Model from `turns[].modelUsage`. Tokens from `inputTokens` (includes `cachedReadTokens`), `outputTokens` and `cacheCreationTokens`. |
