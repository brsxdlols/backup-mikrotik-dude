#!/bin/bash
set -Eeuo pipefail
umask 077
echo "=================================================="
echo " BRUNO FONTES - NETWORK CONSULTING"
echo " BACKUP MANAGER V1.7 - RSC + BACKUP BINARIO"
echo "=================================================="
[[ $(id -u) == 0 ]] || { echo "Execute como root."; exit 1; }
for c in python3 sshpass ssh scp curl zip unzip; do command -v "$c" >/dev/null || { echo "Dependencia ausente: $c"; exit 1; }; done
python3 - "${1:---check}" <<'PY'
import os,re,sys,tempfile,subprocess,shutil,datetime
from pathlib import Path
p=Path('/etc/scripts/mkbkp.sh')
if not p.is_file() or p.is_symlink(): sys.exit('Instalacao nao reconhecida.')
s=p.read_text()
if '# BACKUP MANAGER V1.7' in s: sys.exit('V1.7 ja instalada.')
legacy=bool(re.search(r'^MK_IP=',s,re.M))
manager=bool(re.search(r'^USERSSH=',s,re.M) and 'backup-telegram.conf' in s)
if '# BACKUP MANAGER V1.5' in s:
    legacy=not manager
if legacy == manager: sys.exit('Estrutura desconhecida; nada alterado.')
if legacy:
    config=[]
    for k in ('TOKEN','CHATID','COMPAC'):
        a=re.findall(r'^'+k+r'=.*$',s,re.M)
        if len(a)!=1: sys.exit('Configuracao legacy desconhecida.')
        config+=a
    config='\n'.join(config)
else:
    if not Path('/etc/scripts/backup-telegram.conf').is_file(): sys.exit('Telegram nao configurado.')
    config='. /etc/scripts/backup-telegram.conf\nCOMPAC=zip'
if not any(x in s for x in ('/export hide-sensitive','/export show-sensitive','EXPORT_CMD=','MODES=')): sys.exit('Rotina desconhecida.')
print('Perfil:', 'Legacy' if legacy else 'Backup Manager')
if sys.argv[1]=='--check': print('Diagnostico OK; nada alterado. Use --apply para atualizar.'); sys.exit(0)
if sys.argv[1]!='--apply': sys.exit('Opcao invalida.')
new=r'''#!/bin/bash
# BACKUP MANAGER V1.7
set -Eeuo pipefail
umask 077
IP="${1:-}"
USERSSH="${2:-}"
export SSHPASS="${3:-}"
PORT="${4:-22}"
[[ -n "$IP" && -n "$USERSSH" && -n "$SSHPASS" && "$PORT" =~ ^[0-9]+$ ]] || exit 1
'''+config+r'''
: "${TOKEN:?}" "${CHATID:?}"
D=$(mktemp -d)
trap 'rm -rf -- "$D"' EXIT
SSH=(-p "$PORT" -o ConnectTimeout=15 -o StrictHostKeyChecking=accept-new)
SCP=(-P "$PORT" -o ConnectTimeout=15 -o StrictHostKeyChecking=accept-new)
target="$USERSSH@$IP"
ros(){ sshpass -e ssh "${SSH[@]}" "$target" "$1" </dev/null; }
checked(){
 local out
 out=$(ros "$1" 2>&1) || return 1
 ! grep -qiE 'failure|syntax error|bad command|expected end|not enough permissions|permission denied|input does not match|expected command' <<< "$out"
}
download(){
 local f="$1" n
 for n in 1 2 3; do
  rm -f "$D/$f"
  if sshpass -e scp -O "${SCP[@]}" "$target:$f" "$D/$f" >/dev/null 2>&1 && [[ -s "$D/$f" ]]; then return 0; fi
  rm -f "$D/$f"
  if sshpass -e scp "${SCP[@]}" "$target:$f" "$D/$f" >/dev/null 2>&1 && [[ -s "$D/$f" ]]; then return 0; fi
  sleep 3
 done
 return 1
}
alert(){ curl -fsS --max-time 30 --data-urlencode "chat_id=$CHATID" --data-urlencode "text=$1" "https://api.telegram.org/bot${TOKEN}/sendMessage" >/dev/null 2>&1 || true; }
IDENTITY=$(ros ':put [/system identity get name]' | tr -d '\r') || { alert "❌ Falha SSH: $IP"; exit 1; }
VERSION=$(ros ':put [/system resource get version]' | tr -d '\r') || { alert "❌ Falha RouterOS: $IP"; exit 1; }
SAFE=$(printf '%s' "$IDENTITY" | tr -cd '[:alnum:]_-')
REMOTE="routeros-${SAFE:-mikrotik}-$(date +%Y%m%d-%H%M%S)-$$"
RSC="$REMOTE.rsc"
BIN="$REMOTE.backup"
FILES=()
echo "📡 Identity: $IDENTITY"
echo "💾 Gerando export RouterOS..."
case "$VERSION" in
 6.*) MODES=("" "show-sensitive");;
 7.*) MODES=("show-sensitive" "hide-sensitive=no");;
 *) MODES=("show-sensitive" "hide-sensitive=no");;
esac
for mode in "${MODES[@]}"; do
 checked "/file remove [find where name=\"$RSC\"]" || true
 if checked "/export $mode file=\"$REMOTE\"" && download "$RSC" && ! grep -qiE '^#.*(error|failure|timeout)' "$D/$RSC"; then
  FILES+=("$RSC")
  break
 fi
done
checked "/file remove [find where name=\"$RSC\"]" || true
echo "💾 Gerando backup binário..."
if checked "/system backup save name=\"$REMOTE\"" && download "$BIN"; then FILES+=("$BIN"); fi
checked "/file remove [find where name=\"$BIN\"]" || true
if [[ " ${FILES[*]} " != *" $RSC "* || " ${FILES[*]} " != *" $BIN "* ]]; then
 alert "❌ Falha de backup completo: $IDENTITY (RSC ou backup binário ausente)"
 echo "❌ Backup incompleto: ambos .rsc e .backup são obrigatórios; Telegram não enviado."
 exit 1
fi
cd "$D"
if [[ "$COMPAC" == zip ]]; then
 ARCHIVE="$REMOTE.zip"
 zip -q "$ARCHIVE" "${FILES[@]}"
 unzip -tq "$ARCHIVE" >/dev/null
else
 ARCHIVE="$REMOTE.tar.gz"
 tar -zcf "$ARCHIVE" "${FILES[@]}"
 tar -tzf "$ARCHIVE" >/dev/null
fi
STATUS="⚠️ Backup parcial"
(( ${#FILES[@]} == 2 )) && STATUS="✅ RSC + backup binário gerados"
CREDENTIALS="⚠️ Credenciais: não verificadas"
if [[ " ${FILES[*]} " == *" $RSC "* ]]; then
 CREDENTIALS=$(python3 - "$D/$RSC" <<'AUDIT'
import re,sys
from pathlib import Path
s=Path(sys.argv[1]).read_text(errors='replace')
s=re.sub(r'\\\r?\n[ \t]*','',s)
pattern=r'(?<!\S)(?:password|secret|private-key|preshared-key|ipsec-secret|authentication-password|encryption-password|wpa-pre-shared-key|wpa2-pre-shared-key|passphrase)=("(?:\\.|[^"\\])*"|[^\s]+)'
count=0
for line in s.splitlines():
    if line.lstrip().startswith('#'): continue
    for m in re.finditer(pattern,line,re.I):
        v=m.group(1).strip('"')
        if v and not re.fullmatch(r'\*+|<hidden>|<redacted>|\[hidden\]',v,re.I):
            count+=1
print('🔐 Credenciais: campos presentes ({}); completude não auditada'.format(count) if count else '⚠️ Credenciais: nenhum campo sensível identificado')
AUDIT
 ) || CREDENTIALS="⚠️ Credenciais: não verificadas"
fi
SIZE=$(python3 -c 'import os,sys; print(("{:.1f}".format(os.path.getsize(sys.argv[1])/1024)).replace(".",",")+" KB")' "$ARCHIVE")
CAPTION="💾 ROUTEROS - $IDENTITY
📅 Backup: $(date +%d/%m/%Y)
🕐 Horário: $(date +%H:%M:%S)
📦 Arquivo: $ARCHIVE
📊 Tamanho: $SIZE
⚙️ RouterOS: $VERSION
$STATUS
$CREDENTIALS"
echo "📲 Enviando ao Telegram..."
if RESP=$(curl -fsS --connect-timeout 15 --max-time 180 -F "chat_id=$CHATID" -F "caption=$CAPTION" -F "document=@$D/$ARCHIVE" "https://api.telegram.org/bot${TOKEN}/sendDocument") && printf '%s' "$RESP" | python3 -c 'import json,sys;sys.exit(0 if json.load(sys.stdin).get("ok") is True else 1)'; then
 echo "✅ Backup RouterOS enviado com sucesso."
else
 install -d -m 700 /var/lib/mkbkp/pendentes
 install -m 600 "$ARCHIVE" "/var/lib/mkbkp/pendentes/$ARCHIVE"
 echo "❌ Falha no Telegram; arquivo preservado."
 exit 1
fi
(( ${#FILES[@]} == 2 )) || exit 2
'''
bk=Path(tempfile.mkdtemp(prefix='mkbkp-v16-',dir='/root'))
shutil.copy2(p,bk/p.name)
os.chmod(bk/p.name,0o600)
fd,tmp=tempfile.mkstemp(dir=str(p.parent))
try:
    with os.fdopen(fd,'w') as f: f.write(new)
    os.chmod(tmp,0o700)
    subprocess.run(['bash','-n',tmp],check=True)
    os.replace(tmp,p)
finally:
    if os.path.exists(tmp): os.unlink(tmp)
print('Atualizado. Rollback:',bk/p.name)
print('Cron, menu e The Dude nao alterados.')
PY
