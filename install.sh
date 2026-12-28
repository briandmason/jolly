#!/bin/bash
# Link every tool in bin/ into ~/bin, where hooks, jobs and sessions call it by name.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
"$here/bin/board" upgrade
"$here/bin/board" doctor
mkdir -p ~/bin
for f in "$here"/bin/*; do
  [ -f "$f" ] && [ -x "$f" ] || continue
  ln -sfn "$f" ~/bin/"$(basename "$f")"
done
echo "LINK ~/bin/* -> $here/bin/* ($(ls "$here/bin" | wc -l | tr -d ' ') tools)"
