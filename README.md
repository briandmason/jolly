# Jolly

*Not so grim anymore.*

See the [release policy](RELEASES.md). Run `board version` to check your installation.

A local-first agent swarm manager for running parallel coding agents (Claude Code, Gemini / Antigravity, Codex) across multiple machines without losing track of what you asked for.

- **Orders**: double-entry deliverable ledger backed by SQLite FTS5, carrying your verbatim request, verification command, assigned worker, and host placement.
- **Multi-host workers**: detached `tmux` workers in isolated git worktrees that you can spawn, inspect, chat with 1:1, migrate between machines, and kill cleanly across SSH-synced peers.
- **Automatic context rollover**: live context-window tracking with clean handoff into a fresh session (`self-resume`) once a session crosses your threshold, plus automatic cross-host handoff (`to-homebase`) when a laptop goes on low battery or you mark a worker to move.
- **Hardware load queue**: `simq` serializes heavy builds, tests, and simulator runs based on live CPU/memory/thermal/battery load instead of arbitrary static caps.
- **Mobile web UI with speech to text**: single-file web UI (`board serve`) + optional always-on thin front proxy (`front/front.py`) with local `whisper.cpp` voice input, one inbox for agent questions, and direct worker terminal chat.

## Quick start

```bash
git clone https://github.com/bkazez/jolly.git
cd jolly
./install.sh          # links bin/* into ~/bin
board doctor          # verify configuration and database
```

Start the local web UI:

```bash
board serve --port 7780
```

## Plugins

Run `board plugin list` to see the bundled integrations. See the [plugin guide](plugins/README.md) for configuration and upgrade behavior.

## Operator identity

Set the human operator before starting the board or running CLI commands:

```bash
export JOLLY_USER=alex
export JOLLY_DISPLAY_NAME="Alex Rivera"
board serve --port 7780
```

Use the same settings on each peer and in any service or hook that runs
`board`. Restart running servers and refresh the dashboard after a change.
`JOLLY_USER` selects the inbox, dashboard author and recipient of plan and
review requests. Use a unique handle such as `alex` or `@alex`. Handles are
lowercased. The optional display name defaults to the capitalized handle.

The installer saves the local username for new boards and keeps `@ben` on existing boards unless overridden. Historical authors
and mentions stay unchanged, so changing the handle leaves earlier requests
addressed to the old handle. The `board ben` alias, `--ben` flags and existing
database and JSON field names remain compatible. The handle identifies the
operator in messages and does not authenticate users.

## Core commands

```bash
# Orders (work requests you made)
board order add "Fix mobile composer" --deliverable "Clean mobile keyboard focus" --room app
board order ls
board order done 1

# Detached tmux workers (local or remote peer)
board worker spawn ui-fix --dir ~/Projects/app --worktree ui-fix --order 1 --tool claude
board worker spawn peer-fix --host laptop --dir ~/Projects/app --prompt "Run local check"
board worker ls
board worker tail ui-fix
board worker send ui-fix "Also check dark mode"
board worker migrate ui-fix --to homebase
board worker kill ui-fix

# Rooms, search, and cross-host sync
board create app "Main product room"
board post -b app "Shipped v1.2"
board search "keyboard focus"
board sync

# Hardware load queue & context rollover
simq run --heavy --due "+2h" -- pytest
self-resume "Continue order #1..."
close-tab --prune-retired
```

## Agent prompts & skill

- [`prompts/AGENTS.md`](prompts/AGENTS.md): concise generic operating rules for coding agents working under Jolly (orders, rooms, escalation, context rollover, and worktrees).
- [`skills/jolly/SKILL.md`](skills/jolly/SKILL.md): drop-in skill for Claude Code / Antigravity / Codex teaching agents the full CLI.

## Architecture

```
Mobile Web UI (local Whisper STT · single inbox · direct worker chat)
        │
        ▼
SQLite FTS5 Board + Orders Ledger + Cross-Host Action Queue
        │
        ├──▶ Build Host (tmux workers · git worktrees · simq load queue)
        └──▶ Laptop / Peer Hosts (SSH JSONL sync · live migrate · self-update)
                       │
                       └── ctx > cap → self-resume fresh rollover
```

## Tests

Every test script runs standalone with isolated temp state and zero external services:

```bash
./bin/board-test
./bin/board-front-test
./bin/simq-test
./bin/self-resume-test
./bin/to-homebase-test
./bin/close-tab-test
./bin/tab-title-test
```

## License

MIT
