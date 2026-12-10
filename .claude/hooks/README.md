# Claude Code Hooks

This directory contains hooks for Claude Code that automate tasks during development.

## Available Hooks

### 1. Post Tool Use Logger (`post-tool-use.sh`)

**Purpose**: Logs all tool usage to help with debugging and tracking Claude's actions.

**Trigger**: Runs after every tool call (Read, Write, Edit, Bash, etc.)

**Configuration**: Enabled in `.claude/settings.local.json` under the `hooks.PostToolUse` section.

**Log Location**: `.claude/logs/tool-usage-YYYY-MM-DD.log`

**Log Format**:
```
=== Tool Usage: 2025-10-16 09:15:23 ===
Tool: Read
Session: abc123
Input: {"file_path": "/path/to/file.js"}
Response: {"content": "..."}
```

**Features**:
- Creates daily log files with timestamps
- Uses `jq` for clean JSON parsing (falls back to raw logging if jq is not installed)
- Logs tool name, session ID, input parameters, and response
- Never blocks tool execution

**Usage**:
The hook runs automatically once configured. To view logs:
```bash
# View today's log
cat .claude/logs/tool-usage-$(date +%Y-%m-%d).log

# View logs with live updates
tail -f .claude/logs/tool-usage-$(date +%Y-%m-%d).log

# Search logs for specific tool
grep "Tool: Bash" .claude/logs/*.log
```

**Requirements**:
- Optional: `jq` for better JSON formatting (`brew install jq` on macOS)

### 2. User Prompt Submit Hook (`user-prompt-submit.sh`)

**Purpose**: Runs pre-commit linting checks when Claude creates commits.

**Trigger**: Runs when the user's prompt contains "commit" or "git commit"

**Features**:
- Lints Python files with `ruff`
- Lints JavaScript/Vue files with `eslint`
- Blocks commits if linting fails

### 3. Format Reminder (`format-reminder.mjs`)

**Purpose**: Keeps front-end files consistently formatted by telling Claude, right after it writes one, which command formats it.

**Trigger**: `PostToolUse` on `Write` and `Edit`.

**Configuration**: Enabled in `.claude/settings.json` (committed, shared with the team). It runs next to the logger above; the two do not interfere.

**What it does**:
- Looks at the file Claude just wrote (`tool_input.file_path` in the JSON event read from stdin).
- Acts only for `.vue`, `.js`, `.mjs` and `.css` files under `client/`, never under `node_modules/` or `dist/`.
- Acts only if `client/package.json` declares `prettier` (a dependency or a devDependency); otherwise it is silent.
- Reports each file once per session. The reminder is added to Claude's context as `additionalContext`:
  `cd client && npx prettier --write "<file>"`. Claude then runs that command through its normal shell tool.

**Why it does not run Prettier itself**: Prettier is a project dependency, and Claude can write to the project. A hook runs with your full user rights, outside the sandbox, so it must not execute a program that Claude can modify. Running the command through Claude's shell tool keeps it under your permissions and the sandbox.

**Existing files get reformatted once**: `client/.prettierrc` (no semicolons, single quotes, no trailing commas, 120 columns) is the closest fit to the existing code, measured on the commit before this hook: 5 of 8 `.js` files already conform and none of the 17 `.vue` files do. The first time Claude edits an existing view, formatting it changes roughly 13 to 61 lines of that file (measured on `Reports.vue`, `App.vue` and `Inventory.vue`). Expect that noise in the diff of that first edit; later edits stay clean.

**Behaviour on failure**: It never blocks. If the script fails (invalid event, unreadable `client/package.json`), the error goes to stderr in the Claude Code log, exit code 1, and the write that triggered it stays in place.

**State**: the list of already reported files is kept in `claude-format-reminder-<session>.json` in the system temporary directory (file mode `0600`). It holds file paths only.

**Requirements**: Node.js (any version that supports ES modules and `node:` imports, 18 or later), and Prettier declared in `client/package.json` with a `client/.prettierrc`.

**Test it by hand** (prints the JSON reminder; run it from the repository root, and use a session id of your choice):
```bash
echo '{"session_id":"manual-test","cwd":"'"$PWD"'","tool_input":{"file_path":"'"$PWD"'/client/src/App.vue"}}' \
  | CLAUDE_PROJECT_DIR="$PWD" node .claude/hooks/format-reminder.mjs
```
A second run with the same session id prints nothing, by design.

**Not tested here**: the real trigger inside a Claude Code session. Check it with `/hooks`, or by editing a `.vue` file and reading Claude's next turn.

## Disabling Hooks

To temporarily disable a hook, you can:

1. **Comment out in settings**: Edit `.claude/settings.local.json` and remove the hook configuration
2. **Remove execute permission**: `chmod -x .claude/hooks/post-tool-use.sh`
3. **Delete the hook file**: `rm .claude/hooks/post-tool-use.sh`

## Creating Custom Hooks

See the [Claude Code Hooks Documentation](https://docs.claude.com/en/docs/claude-code/hooks.md) for more information on creating custom hooks.

### Available Hook Events:
- `PreToolUse` - Before tool execution
- `PostToolUse` - After tool execution
- `UserPromptSubmit` - When user submits a prompt
- `Stop` - When agent finishes responding
- `SubagentStop` - When subagent finishes
- `SessionStart` - When session starts
- `SessionEnd` - When session ends

### Hook Exit Codes:
- `0` - Success, allow action to proceed
- `2` - Block action and show error message
- Other non-zero - Error occurred

## Troubleshooting

**Hook not running?**
- Check that the hook file is executable: `ls -l .claude/hooks/`
- Verify configuration in `.claude/settings.local.json`
- Check Claude Code logs for errors

**Permission errors?**
- Ensure the hook script has execute permissions: `chmod +x .claude/hooks/*.sh`

**Can't find logs?**
- Logs are created in `.claude/logs/` directory
- Check that `CLAUDE_PROJECT_DIR` environment variable is set correctly
- Try running the hook manually to test: `./.claude/hooks/post-tool-use.sh`
