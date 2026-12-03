#!/bin/bash
# BRUNO FONTES – NETWORK CONSULTING
set -euo pipefail
source_dir="$(cd -- "$(dirname -- "$0")" && pwd)"
exec bash "$source_dir/backup-manager.sh" "$@"
