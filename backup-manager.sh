#!/bin/bash
set -Eeuo pipefail
umask 077
echo "=================================================="
echo " BRUNO FONTES - NETWORK CONSULTING"
echo " BACKUP MANAGER - INSTALADOR UNIVERSAL"
echo "=================================================="
[[ $(id -u) == 0 ]] || { echo "Execute como root."; exit 1; }
BASE="https://raw.githubusercontent.com/brsxdlols/backup-mikrotik-dude/main"
P=/etc/scripts/mkbkp.sh
if [[ -e /opt/backup-manager-v3 || -L /opt/backup-manager-v3 ]]; then
 echo "V3 detectada. Atualizacao separada necessaria."; exit 1
fi
if [[ -L "$P" ]]; then echo "Script simbolico desconhecido. Abortando."; exit 1; fi
if [[ -f "$P" ]] && grep -q '^# BACKUP MANAGER V1.6$' "$P"; then
 echo "V1.6 ja instalada. Nada alterado."; exit 0
fi
D=$(mktemp -d)
trap 'rm -rf -- "$D"' EXIT
if [[ -f "$P" ]]; then
 echo "Instalacao existente detectada."
 curl -fsSL "$BASE/atualizar-backup-v1.6.sh" -o "$D/update.sh"
 bash -n "$D/update.sh"
 bash "$D/update.sh" --check
 bash "$D/update.sh" --apply
elif [[ -e "$P" || -e /etc/scripts/backup-manager.sh || -e /etc/scripts/backup-telegram.conf || -e /etc/scripts/dudebkp.sh || -e /usr/local/bin/backup-manager || -L /usr/local/bin/backup-manager ]]; then
 echo "Instalacao parcial ou desconhecida. Nada alterado."; exit 1
else
 echo "Nova instalacao detectada."
 curl -fsSL "$BASE/instalar-backup-manager-final-v2.sh" -o "$D/install.sh"
 bash -n "$D/install.sh"
 bash "$D/install.sh"
fi
