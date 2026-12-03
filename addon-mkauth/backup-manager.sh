#!/bin/bash
# BRUNO FONTES – NETWORK CONSULTING
set -euo pipefail
umask 077
source_dir="$(cd -- "$(dirname -- "$0")" && pwd)"
if [[ -f "$source_dir/installer.py" ]]; then
    exec /usr/bin/python3 "$source_dir/installer.py" "$@"
fi
if [[ $# -lt 3 || "$1" != "--release" || "$2" != https://github.com/brsxdlols/backup-mikrotik-dude/releases/download/* || ! "$3" =~ ^[0-9a-f]{64}$ ]]; then
    echo "Informe --release URL_RELEASE SHA256 ou execute a partir do pacote revisado." >&2
    exit 2
fi
release="$2"
digest="$3"
shift 3
temporary="$(mktemp -d)"
trap 'rm -rf -- "$temporary"' EXIT
curl --proto '=https' --proto-redir '=https' --max-time 180 -fsSL "$release" -o "$temporary/release.tar.gz"
printf '%s  %s\n' "$digest" "$temporary/release.tar.gz" | sha256sum --check --status
mkdir "$temporary/source"
tar --no-same-owner --no-same-permissions -xzf "$temporary/release.tar.gz" -C "$temporary/source"
bash "$temporary/source/backup-mikrotik-dude/backup-manager.sh" "$@"
