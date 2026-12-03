#!/usr/bin/env python3
"""BRUNO FONTES – NETWORK CONSULTING. Importação em quarentena."""
import argparse
import contextlib
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile

import service

OLD = "/etc/scripts/"
JOBS = {"mkbkp.sh": "routeros", "dudebkp.sh": "dude"}
ARG = r'''(?:"[^"$%\x60\\\r\n]*"|'[^'%\r\n]*'|[A-Za-z0-9_:@./+-]+)'''


def body(path):
    if path.is_symlink() or not path.is_file():
        return ""
    if path.stat().st_size > 16 * 1024**2:
        raise ValueError("arquivo_legado_grande")
    return path.read_text(encoding="utf-8", errors="strict")


def literal(value):
    return value[1:-1] if value.startswith(("'", '"')) else value


def variables(script):
    result = {}
    for line in script.splitlines():
        match = re.fullmatch(r"\s*(?:export )?([A-Z_]+)=(" + ARG + r")\s*", line)
        if match:
            key, value = match.groups()
            if key in result and result[key] != literal(value):
                raise ValueError("configuracao_legada_ambigua")
            result[key] = literal(value)
    return result


def cron_entry(line, system, legacy, config):
    fields = line.split(None, 6 if system else 5)
    if len(fields) != (7 if system else 6):
        raise ValueError("cron_nao_reconhecido")
    minute, hour, monthday, month, weekday = fields[:5]
    if system and fields[5] != "root":
        raise ValueError("usuario_cron_nao_reconhecido")
    match = re.fullmatch(
        r"(?:(?:/bin/)?bash\s+)?/etc/scripts/(mkbkp\.sh|dudebkp\.sh)"
        r"((?:\s+" + ARG + r"){0,4})(?:\s+(?:&>/dev/null|>/dev/null 2>&1))?",
        fields[-1],
    )
    if not match or month != "*":
        raise ValueError("cron_nao_reconhecido")
    args = [literal(value) for value in re.findall(ARG, match[2])]
    if len(args) in (3, 4):
        host, user, password = args[:3]
        port = args[3] if len(args) == 4 else 22
    elif not args and match[1] == "mkbkp.sh":
        values = variables(legacy)
        host, user, password = values["MK_IP"], values["MK_USER"], values["MK_PASS"]
        port = values.get("MK_PORT", 22)
    else:
        raise ValueError("parametros_legados")
    frequency, day = "daily", 1
    if monthday != "*" and weekday == "*":
        frequency, day = "monthly", service.integer(monthday, 1, 31)
    elif weekday != "*" and monthday == "*":
        frequency, day = "weekly", service.integer(weekday, 0, 7) or 7
    elif monthday != "*" or weekday != "*":
        raise ValueError("cron_nao_reconhecido")
    time = "{:02}:{:02}".format(service.integer(hour, 0, 23), service.integer(minute, 0, 59))
    return service.normalize(dict(name=host, kind=JOBS[match[1]], host=host, user=user, password=password,
                                  port=port, time=time, frequency=frequency, day=day,
                                  token=config.get("TOKEN", ""), chat=config.get("CHATID", ""),
                                  enabled=True, mode="both" if config.get("TOKEN") and config.get("CHATID") else "local"))


def cron_files(root):
    crond = root / "etc/cron.d"
    yield root / "etc/crontab", True
    for path in sorted(crond.glob("*")):
        yield path, True
    for folder in ("var/spool/cron/crontabs", "var/spool/cron"):
        for path in sorted((root / folder).glob("*")):
            if path.is_file():
                yield path, False


def active_legacy(root):
    markers = ("/etc/scripts/mkbkp.sh", "/etc/scripts/dudebkp.sh", "/etc/scripts/backup-manager.sh",
               "backup-manager-v3", "/opt/backup-manager-v3/")
    matches = []
    for path, _ in cron_files(root):
        for number, line in enumerate(body(path).splitlines(), 1):
            if line.strip() and not line.lstrip().startswith("#"):
                if path.name.startswith("backup-manager-v3-") or any(marker in line for marker in markers):
                    matches.append(f"{path.relative_to(root)}:{number}")
    return sorted(set(matches))


def inventory(root):
    legacy = body(root / "etc/scripts/mkbkp.sh")
    manager = root / "etc/scripts/backup-manager.sh"
    tg = root / "etc/scripts/backup-telegram.conf"
    v3 = root / "opt/backup-manager-v3"
    profiles = []
    if re.search(r"(?m)^MK_IP=", legacy):
        profiles.append("Legacy")
    if manager.is_file() and tg.is_file() and legacy:
        profiles.append("V2" if "V1.6" in legacy and (root / "etc/scripts/dudebkp.sh").is_file() else "V1/V2")
    if v3.is_dir() and not v3.is_symlink():
        profiles.append("V3")
    if (root / "var/lib/mka-backup-rede/state.sqlite3").is_file():
        profiles.append("Addon")
    config = variables(body(tg)) if tg.is_file() else {}
    if not config and "Legacy" in profiles:
        config = {key: value for key, value in variables(legacy).items() if key in ("TOKEN", "CHATID")}
    devices, issues = {}, []
    for source, system in cron_files(root):
        for number, line in enumerate(body(source).splitlines(), 1):
            if line.lstrip().startswith("#") or not any(OLD + job in line for job in JOBS):
                continue
            location = f"{source.relative_to(root)}:{number}"
            try:
                device = cron_entry(line, system, legacy, config)
                signature = f'{device["kind"]}|{device["host"]}|{device["port"]}'
                if signature in devices:
                    issues.append({"source": location, "issue": "agendamento_duplicado"})
                else:
                    devices[signature] = device
            except (KeyError, ValueError):
                issues.append({"source": location, "issue": "regra_nao_importavel"})
    for client in sorted((v3 / "clientes").glob("*")) if "V3" in profiles else []:
        if client.is_symlink() or not client.is_dir():
            continue
        try:
            target = json.loads(body(client / "telegram.json") or "{}")
            for path in sorted(client.glob("*.json")):
                if path.name == "telegram.json" or path.is_symlink():
                    continue
                item = json.loads(body(path))
                kind = {"mikrotik": "routeros", "dude": "dude"}[item["type"]]
                schedule = v3 / "config/agendamentos" / (client.name + "-" + path.stem + ".json")
                rule = json.loads(body(schedule) or "{}")
                when = "{:02}:{:02}".format(service.integer(rule.get("hour", 2), 0, 23),
                                             service.integer(rule.get("minute", 0), 0, 59))
                device = service.normalize(dict(name=item.get("name", path.stem), kind=kind,
                    host=item["ip"], user=item["username"], password=item["password"], port=item["port"],
                    frequency="daily" if rule.get("enabled") is True else "manual", time=when, enabled=True,
                    token=target.get("token", ""), chat=target.get("chat", ""),
                    mode="both" if target.get("token") and target.get("chat") else "local"))
                signature = f'{device["kind"]}|{device["host"]}|{device["port"]}'
                if signature in devices:
                    issues.append({"source": str(path.relative_to(root)), "issue": "equipamento_duplicado"})
                else:
                    devices[signature] = device
        except (KeyError, ValueError, TypeError):
            issues.append({"source": str(client.relative_to(root)), "issue": "cadastro_v3_nao_importavel"})
    if not profiles:
        profiles = ["Parcial/desconhecida" if legacy or manager.exists() or tg.exists() or issues else "Sem instalação"]
    return profiles, devices, issues


def import_devices(conn, devices):
    count = 0
    conn.execute("BEGIN IMMEDIATE")
    existing = set()
    for row in conn.execute("SELECT * FROM devices"):
        device = service.read(row)
        existing.add(f'{device["kind"]}|{device["host"]}|{device["port"]}')
    for signature, device in devices.items():
        if signature in existing:
            continue
        key = hashlib.sha256(signature.encode()).hexdigest()[:32]
        service.save(conn, key, dict(device), imported=True)
        count += 1
    return count


def activate(conn, root, keys):
    if active_legacy(root):
        raise ValueError("Ainda existem rotinas antigas. Revise e desative somente as rotinas validadas antes da ativação.")
    conn.execute("BEGIN IMMEDIATE")
    current = dt.datetime.now().astimezone()
    for key in keys:
        row = conn.execute("SELECT * FROM devices WHERE id=? AND imported=1", (key,)).fetchone()
        if not row:
            raise ValueError("Equipamento em quarentena não encontrado.")
        last_edit = conn.execute("SELECT max(ts) FROM audit WHERE operation='save' AND target=?", (key,)).fetchone()[0]
        preview = conn.execute("""SELECT result,created FROM jobs WHERE device=? AND operation='preview' AND state='done'
                               ORDER BY id DESC LIMIT 1""", (key,)).fetchone()
        result = json.loads(preview["result"]) if preview else {}
        if not preview or (last_edit and preview["created"] <= last_edit) or result.get("status") not in ("gerado", "credenciais_nao_verificadas"):
            raise ValueError("É necessário um backup local de validação após a última edição.")
        name = result.get("file", "")
        if not re.fullmatch(r"mka-[0-9a-f]{32}\.zip\.age", name):
            raise ValueError("Arquivo de validação inválido.")
        archive = service.DATA / "archives" / name
        if not archive.is_file() or service.checksum(archive) != result.get("sha256"):
            raise ValueError("Integridade do backup de validação falhou.")
        slot = service.slot(service.read(row), current)
        conn.execute("UPDATE devices SET imported=0,last_slot=? WHERE id=?", (slot, key))
        conn.execute("INSERT INTO audit(ts,actor,operation,target) VALUES(?,?,?,?)",
                     (int(current.timestamp()), "root", "activate", key))


def snapshot(conn):
    base = Path("/var/backups/mka-backup-rede")
    base.mkdir(mode=0o700, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="migration-", dir=str(base)))
    destination = directory / "state.sqlite3"
    with contextlib.closing(sqlite3.connect(str(destination))) as copy:
        conn.backup(copy)
    destination.chmod(0o600)
    return directory


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("/"))
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--stage", action="store_true")
    operation.add_argument("--preview", action="append", metavar="ID")
    operation.add_argument("--activate", action="append", metavar="ID")
    args = parser.parse_args()
    if (args.stage or args.preview or args.activate) and (args.root.resolve() != Path("/") or os.geteuid() != 0):
        parser.exit(1, "Alterações exigem a raiz real e administração local.\n")
    os.umask(0o077)
    try:
        profiles, devices, issues = inventory(args.root)
        print(json.dumps({"perfis": profiles, "equipamentos": len(devices), "pendencias": issues,
                          "rotinas_ativas": active_legacy(args.root)}, ensure_ascii=False))
        if args.stage or args.preview or args.activate:
            with contextlib.closing(service.db()) as conn, conn:
                if args.stage:
                    print("Snapshot preventivo:", snapshot(conn))
                    print(f"Importados em quarentena: {import_devices(conn, devices)}")
                elif args.preview:
                    for key in args.preview:
                        if not conn.execute("SELECT 1 FROM devices WHERE id=? AND imported=1", (key,)).fetchone():
                            raise ValueError("Equipamento em quarentena não encontrado.")
                        service.queue(conn, key, "preview", "homologacao")
                    print("Validação local adicionada à fila.")
                else:
                    print("Snapshot preventivo:", snapshot(conn))
                    activate(conn, args.root, args.activate)
                    print("Equipamentos ativados.")
    except (OSError, ValueError, TypeError) as exc:
        if isinstance(exc, ValueError) and str(exc).startswith(("Ainda", "Equipamento", "É necessário", "Arquivo de validação", "Integridade")):
            parser.exit(1, str(exc) + "\n")
        parser.exit(1, "Inventário ou migração interrompidos.\n")


if __name__ == "__main__":
    main()
