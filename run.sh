#!/usr/bin/env bash
# Run any project command: ./run.sh <command> [args]   (./run.sh alone lists them)
cd "$(dirname "${BASH_SOURCE[0]}")" || exit 1
if [[ ! -x .venv/bin/python ]]; then
  echo "run ./setup.sh first" >&2
  exit 1
fi
exec .venv/bin/python -m host "$@"
