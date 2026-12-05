#!/usr/bin/env bash
set -Eeuo pipefail

if [[ $# -ne 1 ]]; then
  printf 'Usage: %s WORKING_DIR\n' "$0" >&2
  printf 'Requests a graceful stop after the active task finishes.\n' >&2
  exit 2
fi

working_dir="$1"
if [[ ! -d "$working_dir" ]]; then
  printf 'Working directory does not exist: %s\n' "$working_dir" >&2
  exit 2
fi
working_dir="$(cd "$working_dir" && pwd)"
stop_file="$working_dir/STOP_AGENT_LOOP"

touch "$stop_file"
printf 'Graceful stop requested: %s\n' "$stop_file"
printf 'The active agent will be allowed to finish; remove the marker to resume.\n'
