# Updating from the guarded alpha

Install the 0.x bridge (VERSION, migration tooling and release guard) on
**every** host while main is still on 0.x. An older updater cannot enforce
a boundary it has never received. Confirm `board version`, `board doctor`
and `board self-update --help` on each machine.

Automatic updates via CLI, web and remote jobs only fast-forward a clean
main branch within its major version. Explicit release selection requires
the local CLI on each host and an exact tag on the trusted origin. The tag
must match VERSION. This is a consistency check, not signature verification.

Once the maintainer has published v1.0.0, stop writes, sync and services.
Run from the checkout with the usual HOME and absolute BOARD_DB if customized:

```sh
board self-update --to 1.0.0 --check
board self-update --to 1.0.0
```

The check fetches the tag and checks the current installation without
installing anything. The install saves the old revision and a verified
snapshot before fast-forwarding, applying migrations, checking health and
installing links. Record the printed paths. On failure keep services stopped
and follow UPGRADING.md. Restart after all peers pass. Never install a major
by moving main underneath an unguarded running client.

Sync protocol 1 is shared by legacy, alpha and plugin releases. Imports
reject an explicitly incompatible header before applying records. Earlier
clients omit the header field and are treated as protocol 1.
