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
MANAGER=/etc/scripts/backup-manager.sh
D=$(mktemp -d)
trap 'rm -rf -- "$D"' EXIT
fetch_checked(){
 local url="$1" out="$2"
 curl -fsSL --connect-timeout 15 --max-time 180 "$url" -o "$out"
 [[ -s "$out" ]] || { echo "Download vazio: $url" >&2; return 1; }
 bash -n "$out" || { echo "Sintaxe shell inválida: $url" >&2; return 1; }
}
if [[ -e /opt/backup-manager-v3 || -L /opt/backup-manager-v3 ]]; then
 echo "V3 detectada. Atualizacao separada necessaria."; exit 1
fi
if [[ -L "$P" || -L "$MANAGER" || -L /usr/local/bin/backup-manager ]]; then
 echo "Script simbolico desconhecido. Abortando."; exit 1
fi
if [[ -f "$P" ]] && grep -q '^# BACKUP MANAGER V1.7$' "$P"; then
 echo "V1.7 ja instalada; nada a atualizar."
elif [[ -f "$P" ]]; then
 echo "Instalacao RouterOS existente detectada; atualizando com backup previo."
 fetch_checked "$BASE/atualizar-backup-v1.6.sh" "$D/update.sh"
 bash "$D/update.sh" --check
 bash "$D/update.sh" --apply
elif [[ -e "$MANAGER" || -e /etc/scripts/backup-telegram.conf || -e /etc/scripts/dudebkp.sh || -e /usr/local/bin/backup-manager ]]; then
 echo "Instalacao parcial ou desconhecida. Nada alterado."; exit 1
else
 echo "Nova instalacao detectada."
 fetch_checked "$BASE/instalar-backup-manager-final-v2.sh" "$D/install.sh"
 bash "$D/install.sh"
fi
if [[ -f "$P" ]] && grep -q '^# BACKUP MANAGER V1.7$' "$P"; then
 echo "✅ Rotina RouterOS V1.7 instalada. Exige .rsc e .backup, valida o ZIP e envia ao Telegram."
else
 echo "⚠️ Instalacao concluida sem marcador V1.7; valide o menu e o historico antes de agendar."
 exit 1
fi
