# Connecting Career Memory to Claude Desktop (MCP)

The career-memory MCP server exposes your achievement tools to MCP clients like
Claude Desktop, so you can search and draft from your career data right inside a
Claude conversation.

## Prerequisites

- The project is installed (`make install`) and the database is running
  (`make up`) with your data in it.
- Your `.env` is configured (the MCP server uses the same settings as the app —
  database URL, provider API key, etc.).

## 1. Add the server to `claude_desktop_config.json`

Open Claude Desktop's config file:

- **macOS:** `~/Library/Application Support/Claude/claude_desktop_config.json`
- **Windows:** `%APPDATA%\Claude\claude_desktop_config.json`

Add a `career-memory` entry under `mcpServers`. Use the **absolute path** to the
project's virtualenv Python and the project directory:

```json
{
  "mcpServers": {
    "career-memory": {
      "command": "/absolute/path/to/Larder/.venv/bin/python",
      "args": ["-m", "scripts.run_mcp_server"],
      "cwd": "/absolute/path/to/Larder"
    }
  }
}
```

Notes:
- `command` must point at the project's venv Python so the dependencies resolve.
- `cwd` must be the project root so `app` and `scripts` are importable and `.env`
  is found.
- On Windows, use `.venv\\Scripts\\python.exe` and escape backslashes in JSON.

## 2. Restart Claude Desktop and verify the connection

1. Fully quit and reopen Claude Desktop.
2. Open a new chat and look for the tools/plug icon — `career-memory` should be
   listed with its tools.
3. If it isn't, check Claude Desktop's MCP logs:
   - **macOS:** `~/Library/Logs/Claude/mcp*.log`
   The most common issues are a wrong `command`/`cwd` path or the database not
   running.

You can also smoke-test the server from a terminal — it should start and wait on
stdio without printing errors:

```bash
cd /absolute/path/to/Larder
.venv/bin/python -m scripts.run_mcp_server
# Ctrl-C to exit
```

## 3. Example queries to try

Once connected, ask Claude things like:

- "Search my achievements for anything about performance optimization."
- "What are my strongest skills, and where are my gaps for a Staff Engineer role?"
- "Draft 5 resume bullets from my top database-related achievements."
- "Find me 3 STAR stories about cross-functional collaboration."
- "Write a performance review covering 2025-01-01 to 2025-06-30."

Claude will call the matching MCP tool, which queries your database and (for the
drafting tools) synthesizes the result.

## Available tools

| Tool | What it does |
|---|---|
| `search_achievements` | Hybrid (semantic + keyword) search over achievements |
| `get_achievement_detail` | Full details for one achievement by id |
| `aggregate_skills` | Skills with frequency and recency |
| `identify_gaps` | Skill-gap analysis against a target role |
| `draft_resume_bullets` | Resume bullets from chosen achievements |
| `draft_review_narrative` | Performance-review narrative for a date range |
| `find_star_examples` | STAR-method stories for a theme |
