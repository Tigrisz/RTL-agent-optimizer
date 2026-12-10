#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
set -a
source ./tools.env
set +a
exec python3 -m scripts.run_opti_demo "$@"
