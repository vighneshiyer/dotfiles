#!/usr/bin/env bash
set -euo pipefail

list() {
  aerospace list-windows --monitor all --app-bundle-id org.mozilla.firefox \
    --format '%{window-id}' | sort
}

target="$(aerospace list-workspaces --focused)"
before="$(list)"

firefox "$@" &

wid=""
for _ in $(seq 200); do
  sleep 0.05
  wid="$(comm -13 <(echo "$before") <(list) | head -n1)"
  [ -n "$wid" ] && break
done
[ -z "$wid" ] && exit 0

ws="$(aerospace list-windows --monitor all --app-bundle-id org.mozilla.firefox \
        --format '%{window-id} %{workspace}' | awk -v w="$wid" '$1==w {print $2}')"

# Firefox's handoff focuses its last-used window first, so AeroSpace may have
# placed the new window on that window's workspace instead of ours.
if [ "$ws" != "$target" ]; then
  aerospace move-node-to-workspace --window-id "$wid" "$target"
  aerospace workspace "$target"
fi
aerospace focus --window-id "$wid"
