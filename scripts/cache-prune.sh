#!/usr/bin/env bash
# Evict oldest cached tiles (by mtime) when the cache exceeds CACHE_MAX_BYTES.
# Prunes down to 90% of the cap using consistent 1 KiB block units.
# Safe to run from cron; uses flock.
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

# Read only the keys we need from .env (no sourcing of arbitrary content).
env_get() {
  { grep -E "^$1=" .env 2>/dev/null || true; } | tail -n1 | cut -d= -f2- |
    tr -d '\r' |
    sed 's/[[:space:]]*#.*$//; s/^[[:space:]]*//; s/[[:space:]]*$//; s/^"//; s/"$//; s/^'\''//; s/'\''$//'
}

HOST_DATA_DIR="$(env_get HOST_DATA_DIR)"
HOST_DATA_DIR="${HOST_DATA_DIR:-./data}"
CACHE_MAX_BYTES="$(env_get CACHE_MAX_BYTES)"
CACHE_MAX_BYTES="${CACHE_MAX_BYTES:-2147483648}"

if ! [[ "$CACHE_MAX_BYTES" =~ ^[0-9]+$ ]] || [ "$CACHE_MAX_BYTES" -le 0 ]; then
  echo "Invalid CACHE_MAX_BYTES: '$CACHE_MAX_BYTES'" >&2
  exit 1
fi

case "$HOST_DATA_DIR" in /*) ;; *) HOST_DATA_DIR="$PROJECT_DIR/${HOST_DATA_DIR#./}";; esac
CACHE_PATH="$HOST_DATA_DIR/cache"

[ -d "$CACHE_PATH" ] || exit 0
LOCK_FILE="$PROJECT_DIR/.cache-prune.lock"
exec 9>"$LOCK_FILE"
flock -n 9 || exit 0

cap_kb=$(( CACHE_MAX_BYTES / 1024 ))
used_kb=$(du -sk "$CACHE_PATH" | cut -f1)
if [ "$used_kb" -le "$cap_kb" ]; then
  exit 0
fi

target_kb=$(( cap_kb * 9 / 10 ))
excess_kb=$(( used_kb - target_kb ))

# Drain stdin in awk (no `exit`) to avoid SIGPIPE under `set -euo pipefail`.
# Skip files modified in the last minute and *.tmp files to avoid races.
find "$CACHE_PATH" -type f ! -name '*.tmp' -mmin +1 -printf '%T@ %k %p\n' | sort -n |
  awk -v need="$excess_kb" 'freed < need { freed += $2;
       sub(/^[^ ]+ [^ ]+ /, ""); print }' |
  xargs -r -d '\n' rm -f --

find "$CACHE_PATH" -mindepth 1 -type d -empty -mmin +10 -delete
echo "$(date -Is) pruned cache: was ${used_kb} KiB, cap ${cap_kb} KiB, now $(du -sk "$CACHE_PATH" | cut -f1) KiB"
