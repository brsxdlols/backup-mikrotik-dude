#!/usr/bin/env python3
"""BRUNO FONTES – NETWORK CONSULTING."""
import argparse
import contextlib
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import shutil
import shlex
import secrets
import socket
import signal
import stat
import subprocess
import tempfile
import time
import sys

NAME = "mka-backup-rede"
SRC = Path(__file__).resolve().parent
LIB = Path("/usr/local/lib") / NAME
DATA = Path("/var/lib") / NAME
CONF = Path("/etc") / NAME
ADMIN = Path("/opt/mk-auth/admin")
WEB = ADMIN / "addons/backup_mikrotik_dude"
MENU = ADMIN / "addons/addon.js"
BIN = Path("/usr/local/bin") / NAME
CRON = Path("/etc/cron.d") / NAME
BRIDGE_CRON = Path("/etc/cron.d") / (NAME + "-web")
SUDO = Path("/etc/sudoers.d") / NAME
SNAPSHOTS = Path("/var/backups") / NAME
BEGIN = "// BACKUP MIKROTIK E THE DUDE INICIO"
END = "// BACKUP MIKROTIK E THE DUDE FIM"
MENU_BLOCK = BEGIN + '\nadd_menu.provedor(JSON.stringify({plink: window.location.origin + "/admin/addons/backup_mikrotik_dude/", ptext: "&#128190; Backup MikroTik e The Dude"}));\n' + END
TELEGRAM_MARKER = re.compile(r"^// BACKUP TELEGRAM INICIO\r?\n(?:(?!^// BACKUP TELEGRAM INICIO).)*?^// BACKUP TELEGRAM FIM[ \t]*(?:\r?\n|$)", re.M | re.S)


def run(*args):
    return subprocess.run([str(arg) for arg in args], check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=30)


def atomic(path, content, mode, uid=None, gid=None):
    if path.is_symlink():
        raise ValueError("Destino é um link simbólico.")
    fd, temporary = tempfile.mkstemp(prefix=".backup-rede-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            os.fchmod(stream.fileno(), mode)
            if uid is not None:
                os.fchown(stream.fileno(), uid, gid)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def hash_bytes(content):
    return hashlib.sha256(content).hexdigest()


def plan_menu(text):
    if text.count(BEGIN) != text.count(END) or text.count(BEGIN) > 1:
        raise ValueError("Marcadores do menu inconsistentes.")
    newline = "\r\n" if "\r\n" in text else "\n"
    block = MENU_BLOCK.replace("\n", newline) + newline
    existing = None
    if BEGIN in text:
        pattern = r"^" + re.escape(BEGIN) + r"\r?\n.*?^" + re.escape(END) + r"[ \t]*(?:\r?\n|$)"
        existing = re.search(pattern, text, re.S | re.M)
        if not existing:
            raise ValueError("Ordem inválida dos marcadores no menu.")
    without_link = text[:existing.start()] + text[existing.end():] if existing else text
    telegram = list(TELEGRAM_MARKER.finditer(without_link))
    if len(telegram) == 1 and '"/admin/addons/backup_telegram/"' in telegram[0].group():
        index = telegram[0].end()
        separator = "" if without_link[:index].endswith("\n") else newline
        return without_link[:index] + separator + block + without_link[index:]
    if existing:
        return text[:existing.start()] + block + text[existing.end():]
    separator = "" if not text or text.endswith("\n") else newline
    return text + separator + block


def mark(snapshot, state):
    atomic(snapshot / "state", (state + "\n").encode(), 0o600)


def rollback(snapshot):
    records = json.loads((snapshot / "manifest.json").read_text())
    for record in reversed(records):
        path = Path(record["path"])
        if path.is_symlink():
            raise ValueError("Destino de rollback inesperado. Revise o snapshot.")
        current = hash_bytes(path.read_bytes()) if path.is_file() else None
        if current == record["old_hash"]:
            continue
        if current != record["new_hash"]:
            raise ValueError("Arquivo alterado após a instalação: " + str(path))
        if record["old_hash"] is None:
            path.unlink()
        else:
            original = (snapshot / record["backup"]).read_bytes()
            if hash_bytes(original) != record["old_hash"]:
                raise ValueError("Snapshot alterado.")
            atomic(path, original, record["mode"], record["uid"], record["gid"])
    mark(snapshot, "restored")


def apply(files, verify):
    snapshot = Path(tempfile.mkdtemp(prefix="install-", dir=str(SNAPSHOTS)))
    records = []
    for path, content, mode in files:
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError("Destino inesperado: " + str(path))
        old = path.read_bytes() if path.exists() else None
        previous = path.stat() if old is not None else None
        if old == content and stat.S_IMODE(previous.st_mode) == mode:
            continue
        record = dict(path=str(path), backup=str(len(records)), new_hash=hash_bytes(content),
                      old_hash=None if old is None else hash_bytes(old))
        if previous:
            record.update(mode=stat.S_IMODE(previous.st_mode), uid=previous.st_uid, gid=previous.st_gid)
            atomic(snapshot / record["backup"], old, 0o600)
        records.append(record)
    atomic(snapshot / "manifest.json", json.dumps(records).encode(), 0o600)
    mark(snapshot, "pending")
    destinations = {str(path): (path, content, mode) for path, content, mode in files}
    try:
        for record in records:
            path, content, mode = destinations[record["path"]]
            old = hash_bytes(path.read_bytes()) if path.exists() else None
            if old != record["old_hash"]:
                raise ValueError("Arquivo alterado durante a instalação.")
            atomic(path, content, mode, 0, 0)
        verify()
        mark(snapshot, "applied")
    except BaseException:
        rollback(snapshot)
        raise
    return snapshot


def php_runtime(requested):
    candidates = [requested] if requested else ["/usr/bin/php", "/usr/bin/php8.0", "/usr/bin/php7.1"]
    for binary in candidates:
        if not binary or not os.path.isfile(binary):
            continue
        try:
            version = run(binary, "-r", 'if (!extension_loaded("mysqli")) exit(1); echo PHP_VERSION_ID;')
            if int(version.stdout) >= 70100:
                run(binary, "-l", SRC / "web/index.php")
                return binary
        except (ValueError, subprocess.SubprocessError):
            continue
    raise ValueError("PHP CLI >= 7.1 com mysqli não localizado.")


def import_host_keys(devices, target, gid):
    from paramiko import HostKeys

    source = Path("/root/.ssh/known_hosts")
    if not source.is_file() or source.is_symlink() or source.stat().st_uid != 0 or source.stat().st_mode & 0o022:
        return 0
    legacy = HostKeys(str(source))
    installed = HostKeys(str(target))
    entries = []
    seen = set()
    for device in devices:
        host, port = device["host"], device["port"]
        name = host if port == 22 else f"[{host}]:{port}"
        if name in seen or installed.lookup(name):
            continue
        match = legacy.lookup(name)
        if match:
            entries.extend(f"{name} {key.get_name()} {key.get_base64()}" for key in match.values())
            seen.add(name)
    if entries:
        content = target.read_bytes().rstrip(b"\r\n")
        separator = b"\n" if content else b""
        atomic(target, content + separator + ("\n".join(entries) + "\n").encode(), 0o640, 0, gid)
    return len(seen)


def install(args):
    import grp
    import pwd
    from cryptography.fernet import Fernet
    from migration import import_devices, inventory, snapshot as migration_snapshot
    import service
    import paramiko

    if sys.version_info < (3, 8) or tuple(map(int, paramiko.__version__.split(".")[:2])) < (3, 2):
        raise ValueError("Requer Python 3.8+ e Paramiko 3.2+.")
    for cmd in ("sudo", "visudo", "useradd", "runuser"):
        if not shutil.which(cmd):
            raise ValueError("Dependência ausente: " + cmd)
    python_path = Path(sys.executable).resolve()
    age_bin = args.age_bin or shutil.which("age")
    if not age_bin and (args.recipients or (CONF / "recipients").is_file()):
        raise ValueError("Dependência ausente: age")
    if age_bin:
        age_bin = Path(age_bin).resolve()
    for executable in (python_path, age_bin):
        if executable is None:
            continue
        if not executable.is_file() or not os.access(executable, os.X_OK) or any(
            path.stat().st_uid != 0 or path.stat().st_mode & 0o022 for path in (executable, *executable.parents)
        ):
            raise ValueError("Executável precisa estar em diretório administrado por root.")
    for path in (Path("/opt/mk-auth/include/addons.inc.hhvm"), Path("/opt/mk-auth/include/conexao.php"), MENU):
        if not path.is_file() or path.is_symlink():
            raise ValueError("Estrutura do MK-AUTH não reconhecida: " + str(path))
    php = php_runtime(args.php)
    web_user = pwd.getpwnam(args.web_user)
    if web_user.pw_uid == 0 or not re.fullmatch(r"[a-z_][a-z0-9_-]*", args.web_user):
        raise ValueError("Usuário web inválido.")
    profiles, devices, issues = inventory(Path("/"))
    print(json.dumps({"perfis": profiles, "importaveis": len(devices), "pendencias": issues}, ensure_ascii=False))
    print("PHP CLI validado:", php)
    if args.check:
        return
    receipt = CONF / "recipients"
    recipients = None
    if args.panel_only:
        if receipt.exists() or CRON.exists() or args.recipients or args.recovery_confirmed:
            raise ValueError("Instalação de painel exige um addon sem agendamento e sem destinatário.")
    elif args.recipients or args.recovery_confirmed:
        if not args.recovery_confirmed or not args.recipients:
            raise ValueError("Informe --recipients e --recovery-confirmed após testar a chave de recuperação offline.")
        recipients = args.recipients.read_bytes()
        keys = [line for line in recipients.splitlines() if line and not line.startswith(b"#")]
        if not keys or not all(re.fullmatch(rb"age1[023456789acdefghjklmnpqrstuvwxyz]{50,90}", key) for key in keys):
            raise ValueError("O arquivo deve conter destinatários públicos age do tipo X25519.")
        with tempfile.TemporaryDirectory() as directory:
            run(age_bin, "-R", args.recipients, "-o", Path(directory) / "probe.age", "/dev/null")
    try:
        worker = pwd.getpwnam(NAME)
    except KeyError:
        run("useradd", "--system", "--user-group", "--home-dir", str(DATA), "--no-create-home", "--shell", "/usr/sbin/nologin", NAME)
        worker = pwd.getpwnam(NAME)
    if worker.pw_uid == 0 or grp.getgrgid(worker.pw_gid).gr_name != NAME:
        raise ValueError("Identidade do worker inesperada.")
    for path in (CONF, CONF / "ssh", DATA, DATA / "staging", DATA / "archives", LIB, WEB):
        if path.is_symlink():
            raise ValueError("Diretório inesperado.")
        path.mkdir(mode=0o700, exist_ok=True)
        is_data = path == DATA or DATA in path.parents
        is_private = path == CONF or CONF in path.parents
        os.chown(path, worker.pw_uid if is_data else 0, worker.pw_gid if is_private or is_data else 0)
        os.chmod(path, 0o700 if is_data else 0o750 if is_private else 0o755)
    config = CONF / "credentials.key"
    if not config.exists():
        atomic(config, Fernet.generate_key() + b"\n", 0o640, 0, worker.pw_gid)
    Fernet(config.read_bytes().strip())
    if not (CONF / "known_hosts").exists():
        atomic(CONF / "known_hosts", b"", 0o640, 0, worker.pw_gid)
    try:
        inherited = import_host_keys(devices.values(), CONF / "known_hosts", worker.pw_gid)
    except (OSError, ValueError, paramiko.SSHException):
        inherited = 0
        print("Não foi possível aproveitar chaves SSH locais. Use o cadastro manual.")
    print("Chaves SSH previamente registradas aproveitadas:", inherited)
    if recipients and receipt.exists() and receipt.read_bytes() != recipients:
        raise ValueError("Destinatário existente diverge. Preserve a recuperação dos arquivos anteriores.")
    if recipients and not receipt.exists():
        atomic(receipt, recipients, 0o640, 0, worker.pw_gid)
    bridge_key = CONF / "bridge.key"
    if not bridge_key.exists():
        atomic(bridge_key, secrets.token_hex(32).encode() + b"\n", 0o640, 0, worker.pw_gid)
    secret = bridge_key.read_bytes().strip()
    if not re.fullmatch(rb"[a-f0-9]{64}", secret):
        raise ValueError("Chave da ponte local inválida.")
    atomic(WEB / "bridge-key.php", b"<?php return '" + secret + b"';\n", 0o640, 0, web_user.pw_gid)
    wrapper = ('#!/bin/sh\numask 077\nexport PATH=/usr/bin:/bin\n'
               + ('export MKA_REDE_AGE=' + shlex.quote(str(age_bin)) + '\n' if age_bin else '')
               + 'exec ' + shlex.quote(str(python_path)) + ' -I /usr/local/lib/mka-backup-rede/entry.py "$@"\n').encode()
    entry = b'import sys\nsys.path.insert(0,"/usr/local/lib/mka-backup-rede")\nimport service\nservice.main()\n'
    files = [(LIB / name, (SRC / name).read_bytes(), 0o644) for name in ("service.py", "transport.py", "telegram.py", "migration.py")]
    files += [(WEB / name, (SRC / "web" / name).read_bytes(), 0o644) for name in ("index.php", "app.js", "app.css")]
    native_wrapper = WEB / "addons.class.php"
    if native_wrapper.is_symlink():
        if native_wrapper.resolve() != Path("/opt/mk-auth/include/addons.inc.hhvm").resolve():
            raise ValueError("Destino inesperado do link de autenticação: " + str(native_wrapper.resolve()))
    else:
        files.append((native_wrapper, b"<?php require_once '/opt/mk-auth/include/addons.inc.hhvm';\n", 0o644))
    bridge_schedule = f"PATH=/usr/bin:/bin\n* * * * * {NAME} {BIN} bridge >/dev/null 2>&1\n"
    if args.panel_only:
        bridge_schedule += f"* * * * * {NAME} {BIN} diagnose >/dev/null 2>&1\n"
    files += [(LIB / "entry.py", entry, 0o644), (BIN, wrapper, 0o755),
              (MENU, plan_menu(MENU.read_bytes().decode("utf-8")).encode(), stat.S_IMODE(MENU.stat().st_mode)),
              (BRIDGE_CRON, bridge_schedule.encode(), 0o644)]
    if SUDO.is_file():
        files.append((SUDO, b"# A ponte local do painel funciona sem sudo.\n", 0o440))
    if not args.panel_only:
        files.append((CRON, (f"PATH=/usr/bin:/bin\n* * * * * {NAME} {BIN} tick >/dev/null 2>&1\n").encode(), 0o644))
    def verify():
        run(php, "-l", WEB / "index.php")
        run("runuser", "-u", NAME, "--", BIN, "bridge-stop")
        time.sleep(0.25)
        process = subprocess.Popen(["runuser", "-u", NAME, "--", str(BIN), "bridge"],
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, start_new_session=True)
        for _ in range(25):
            time.sleep(0.2)
            try:
                with socket.create_connection(("127.0.0.1", 37641), timeout=1) as connection, connection.makefile("rb") as response:
                    nonce = secrets.token_hex(32).encode()
                    connection.sendall(nonce + b"\n")
                    expected = hmac.new(secret, nonce, hashlib.sha256).hexdigest().encode() + b"\n"
                    if not hmac.compare_digest(response.readline(66), expected):
                        raise ValueError("A ponte local apresentou uma identidade diferente.")
                    connection.sendall(secret + b'\n{"action":"status"}\n')
                    if json.loads(response.readline(4 * 1024**2)).get("ok") is True:
                        if devices:
                            with contextlib.closing(service.db()) as db, db:
                                backup = migration_snapshot(db)
                                imported = import_devices(db, devices)
                            print("Snapshot preventivo de cadastros:", backup)
                            print("Importados em quarentena:", imported)
                        return
                    break
            except (ConnectionRefusedError, TimeoutError):
                if process.poll() not in (None, 0):
                    break
        run("runuser", "-u", NAME, "--", BIN, "bridge-stop")
        raise ValueError("Integração com a ponte local indisponível.")
    snapshot = apply(files, verify)
    print("Snapshot de rollback:", snapshot)


def main():
    import fcntl
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--php")
    parser.add_argument("--age-bin", type=Path)
    parser.add_argument("--panel-only", action="store_true")
    parser.add_argument("--web-user", default="www-data")
    parser.add_argument("--recipients", type=Path)
    parser.add_argument("--recovery-confirmed", action="store_true")
    parser.add_argument("--rollback", type=Path)
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.exit(1, "Execute com administração local.\n")
    os.umask(0o077)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    try:
        if args.check and not args.rollback:
            install(args)
            return
        SNAPSHOTS.mkdir(mode=0o700, exist_ok=True)
        with (SNAPSHOTS / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if args.rollback:
                snapshot = args.rollback.resolve()
                if snapshot.parent != SNAPSHOTS.resolve() or not snapshot.name.startswith("install-"):
                    raise ValueError("Snapshot inválido.")
                rollback(snapshot)
                print("Arquivos de instalação revertidos.")
            else:
                for snapshot in SNAPSHOTS.glob("install-*"):
                    if (snapshot / "state").is_file() and (snapshot / "state").read_text().strip() == "pending":
                        raise ValueError("Instalação interrompida. Reverta primeiro: " + str(snapshot))
                install(args)
    except (OSError, KeyError, ValueError, subprocess.SubprocessError) as exc:
        if isinstance(exc, subprocess.SubprocessError):
            if isinstance(exc, subprocess.CalledProcessError):
                command = Path(exc.cmd[0]).name
                if command in ("visudo", "php", "runuser", "useradd"):
                    print(f"{command} retornou {exc.returncode}.", file=sys.stderr)
                    if command == "visudo" and exc.stderr:
                        print(exc.stderr.decode(errors="replace"), file=sys.stderr)
            parser.exit(1, "Falha de validação ou dependência. Consulte o snapshot local.\n")
        parser.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    main()
