#!/bin/sh
set -eu
base=$(cd "$(dirname "$0")" && pwd)
export PYTHONPATH="$base${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m cli_sessions "$@"
