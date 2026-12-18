# Cortex

**Keep your memory and tools when you switch agents.**

Cortex is a small, self-hosted MCP server for sharing context across agents. Save a handoff in Claude Code, pick it up in Codex, and read the same notes in Hermes. Each note is a Markdown file with its own history in Git.

All you need for memory is Python and Git. Connect [MCPHub](https://github.com/samanhappy/mcphub) if you also want to share external tools through the same endpoint.

## Quick start

Use macOS or Linux with Git at `/usr/bin/git` and [uv](https://docs.astral.sh/uv/getting-started/installation/). uv manages Python 3.11+ and the project dependencies. To get started, run

```sh
git clone https://github.com/schibrikov/cortex.git
cd cortex
uv sync --locked
uv run --locked python -m unittest -v
```

Register a stdio server in your MCP client. The launcher uses the environment created by uv directly, so the client does not need uv on its PATH. Run `uv sync --locked` again after pulling dependency updates. Replace both example paths with absolute paths on the machine running Cortex.

```json
{
  "mcpServers": {
    "cortex": {
      "command": "/absolute/path/to/cortex/.venv/bin/python",
      "args": ["/absolute/path/to/cortex/cortex.py", "owner"]
    }
  }
}
```

The first launch initializes a Git repo for each enabled vault under `vaults/`. No GitHub account or model API key is required. To use one installation from multiple machines, point each client at the same process entry point over authenticated SSH, or run the clients on the same host. Independent installations do not synchronize their vaults.

## Try a handoff

In the first agent, ask

> Save a new note in the work vault at demo/handoff.md. The staging build passed. Next, check the CSV export with an empty file.

Then open a fresh session in another agent using the same vaults and ask

> Search Cortex for CSV export. What should I test next?

The agent must call a tool to retrieve notes. Cortex does not automatically ingest conversations or inject notes into every prompt.

## MCP tools

| Tool | Purpose |
| --- | --- |
| `memory_search` | Search Markdown by keyword or list notes with an empty query. |
| `memory_read` | Read a note and its revision. Supply a commit ID to read a historical version. |
| `memory_write` | Create or replace a note. Pass `expected_revision` as `new` or the revision returned by the latest read. |
| `memory_history` | List the last 20 commits affecting a note. |
| `run_python` | Run a bounded Python expression or program using Monty. The final expression is the result. |

For example, pass this code to `run_python` to get only matching paths.

```python
[entry["path"] for entry in search("CSV")]
```

The script also has `read(vault, path)`, `tools()` and `await call(name, args)`. The last function can call only tools explicitly listed in `SCRIPT_TOOLS` in [cortex.py](cortex.py) and marked read-only by the upstream. Scripts have no direct shell or filesystem access. Use this interpreter only with trusted clients.

## Storage and access

| Profile | Vaults | MCPHub tools |
| --- | --- | --- |
| `owner` | personal, work, family, homelab | All tools available to the configured key |
| `personal` | personal, family, homelab | None |
| `household` | family | None |

A profile limits what the MCP interface exposes. Anyone who controls the launch command or the host account can bypass it. Use separate OS identities and filesystem permissions before granting access to another person. A client with the owner profile may invoke upstream write operations directly.

Writes are serialized per vault. Each changed write creates a commit. If two agents change the same note, the second must read the latest revision and reconcile changes. To restore a note, read its historical content and save that content using the current revision. If you edit files directly, commit the changes in that vault before asking Cortex to write again.

Keep credentials out of notes and Git history. Back up the vaults separately. No remotes or backups are configured automatically.

## Optional MCPHub integration

Cortex looks for a bearer key in `hub.key` alongside `cortex.py` and connects to `http://127.0.0.1:34731/mcp`. Keep the key readable only by the service account. If the gateway is unavailable the local memory tools remain usable.

The included macOS launchd helper installs a login service for a fresh local MCPHub instance. It requires Node.js and npm. Skip it if you already have a gateway. From the project root, run

```sh
mkdir -m 700 hub
(cd hub && npm install --ignore-scripts --save-exact @samanhappy/mcphub@1.3.13)
echo '{}' | uv run --locked python hub_init.py
```

Open [the local dashboard](http://localhost:34731/) and use the admin account. The generated initial password is stored under `ADMIN_PASSWORD` in the private `hub.env` file. Change it in the dashboard. Add upstreams there, then refresh your MCP client. The setup helper creates an all-access system key. Protect the service directory, settings, logs and keys.

For OAuth on a remote Mac, use SSH local forwarding for port 34731 to keep the callback on localhost. The optional [sign-in helper](connect.command) also forwards port 34732 for the five provider names listed in [consent.py](consent.py). It assumes the remote installation is in `~/projects/cortex` and requires an SSH host alias with an already verified key.

```sh
CORTEX_SSH_HOST=my-server ./connect.command
```

To stop and unregister the optional login service, run

```sh
launchctl bootout "gui/$(id -u)" "$HOME/Library/LaunchAgents/local.cortex.mcphub.plist"
```

Move the plist out of the LaunchAgents directory to prevent it from loading again on the next login. This leaves your vaults and gateway configuration intact.
