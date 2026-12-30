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
 MANAGER=/etc/scripts/backup-manager.sh
 ENTRYPOINT=/usr/local/bin/bkp
 if [[ ! -f "$MANAGER" ]]; then
  LEGACY_INSTALLER=/etc/scripts/instalar_backup_manager.sh
  if [[ ! -f "$LEGACY_INSTALLER" || -L "$LEGACY_INSTALLER" ]]; then
   echo "V1.6 detectada, mas não há instalador local confiável para extrair o menu. Nada alterado." >&2
   exit 1
  fi
  MENU_TMP=$(mktemp)
  trap 'rm -f -- "$MENU_TMP"' EXIT
  awk '
   $0 == "cat <<\047MANAGER_EOF\047 > \"$TMPDIR/backup-manager.sh\"" { menu=1; next }
   menu && $0 == "MANAGER_EOF" { found=1; exit }
   menu { print }
   END { if (!found) exit 1 }
  ' "$LEGACY_INSTALLER" > "$MENU_TMP" || {
   echo "Não localizei um bloco de menu completo no instalador local. Nada alterado." >&2
   exit 1
  }
  bash -n "$MENU_TMP" || {
   echo "O menu extraído não passou na validação de sintaxe. Nada alterado." >&2
   exit 1
  }
  install -o root -g root -m 700 "$MENU_TMP" "$MANAGER"
  rm -f -- "$MENU_TMP"
  trap - EXIT
 elif [[ -L "$MANAGER" || ! -x "$MANAGER" ]]; then
  echo "O menu existente não é um arquivo executável confiável. Nada alterado." >&2
  exit 1
 fi
 if [[ -L "$ENTRYPOINT" && "$(readlink -f -- "$ENTRYPOINT" 2>/dev/null || true)" == "$(readlink -f -- "$MANAGER")" ]]; then
  echo "V1.6 detectada; o menu e o atalho bkp já estão disponíveis. Nada alterado."
  exit 0
 fi
 if [[ -e "$ENTRYPOINT" || -L "$ENTRYPOINT" ]]; then
  echo "V1.6 detectada, mas $ENTRYPOINT já existe e não aponta para o menu esperado. Nada alterado." >&2
  exit 1
 fi
 install -d -o root -g root -m 755 /usr/local/bin
 ln -s -- "$MANAGER" "$ENTRYPOINT"
 echo "V1.6 preservada; menu restaurado sem tocar nas rotinas ou crons, e atalho bkp criado."
 exit 0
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
