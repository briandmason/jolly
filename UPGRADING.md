# Offline upgrade and recovery

Stop board servers, writers, queued jobs and peer sync first. Repeat on every
host using its normal account, HOME, BOARD_DB and operator environment.
Run `board upgrade --check` to inspect the installed release without applying
changes. Run `board upgrade --backup` before switching releases. Save the
printed path and the current Git commit. Keep these private.

After switching, run `board upgrade`, then `board doctor`. The upgrade command
backs up before pending changes and records each completed configuration step
separately from SQLite schema initialization. Correct any error and rerun.
Do not resume workers until every host passes. No attachment data or external
tools are changed or included in the snapshot.

For rollback, stop every writer first. Move the current database and any
matching -wal and -shm files aside together. Restore the snapshot's board.db
to the path in manifest.json if present. Move operator.json, plugins.json and
migrations.json from the recorded configuration directory aside and restore
only the copies present in the snapshot. Preserve other files. Switch to the
recorded commit, run install.sh and verify the board before restarting.
Use the snapshot taken **before** the first attempt, not an intermediate retry.
