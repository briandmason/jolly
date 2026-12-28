# Bundled plugins

The installer runs `board upgrade` automatically. On a fresh installation this writes
`{"enabled": []}` to `~/.config/jolly/plugins.json`. When the active board
database already exists, initialization preserves the four legacy plugins.
It never overwrites an existing selection or modifies the database.
If you use `BOARD_DB`, set it before initialization. The selection applies
to the entire user account on this host, including other board databases.

Without a configuration the four legacy plugins stay enabled. Future
plugins are opt-in. Use `board plugin list` to inspect the effective set,
then `board plugin disable NAME` or `board plugin enable NAME` to change it.
Disabling pipeline-render skips the existing delivery checks.

Run `board plugin doctor` to check registration and dashboard files. Restart
servers and refresh open pages after changes. Configure each host separately.
Commands run as the local user. Plugins are trusted code shipped with Jolly.
A project, a board message or a synced database cannot supply a plugin path.

## Adding a bundle

Add `plugins/NAME/plugin.py`, include NAME in `BUNDLED` in
`lib/jolly_plugins.py` and define `register(registry)`. Hooks run in configured
order. Registration should only attach callbacks and paths. Avoid I/O at import
time. A broken enabled bundle stops startup rather than skipping its checks.

For example, a validator can append a note or stop delivery before staging:

```python
def check_files(*, paths, **context):
    if any(str(p).endswith(".private") for p in paths):
        raise SystemExit("Private attachments cannot be posted")
    return ""

def register(registry):
    registry.before_share.append(check_files)
```

A hook exception during validation blocks the operation. Advisory hooks such
as job estimates warn and let the scheduler use its normal defaults.
Run `./bin/plugin-test` to verify registration, configuration and the bundled integrations.

## project-focus

`project_priority(cwd, client)` supplies a boolean for load notices and
scheduler tie breaks. Any true result wins. The bundle asks `BOARD_MANAGE`
(default `~/.local/bin/jolly-manage`) or `SIMQ_MANAGE` (when set) for
`--of CWD` and reads the JSON `focus` field. Without a provider, scheduling
still uses normal priorities, deadlines and load.

## session-profile

The first valid `job_limits(label)` result gives the wait and run estimates
in seconds. All `job_finished(job, code, ended)` observers receive completion.
The bundled adapter uses the existing trusted local Python file at
`SIMQ_SESSION_PROFILE` (default `~/.local/lib/session_profile.py`). A missing
provider leaves the scheduler's normal timeout and ranking rules intact.

## pipeline-render

This delivery policy runs for post, reply and share before staging. It keeps
the existing `mix_hold` setting, WAV metadata and ZIP checks, and
`--not-a-mix WHY` explanation. Disabling it removes the option and skips the
checks, including any existing hold. Settings are retained when disabled.

`share_arguments` callbacks receive an argparse parser. Each `settings` entry
maps a key to a validator that raises ValueError for invalid input.
`before_share` receives keyword arguments `conn`, `paths`, `to`, `args` and
`operator`. It returns an optional note or rejects the delivery.

## audio-review

`describe_attachments(root, files)` callbacks can annotate staged file
metadata. This bundle groups takes by loudness correlation using FFmpeg
when available. Its CSS and JavaScript provide numbered questions, timestamp
seeking and comparison playback. Without it, the board keeps the full message
and renders browser audio controls.

Register trusted local CSS and JS paths in `registry.assets`. These files
are inlined in the dashboard and included in the page version. Dashboard
scripts run in the page context with the same privileges as the board UI.
