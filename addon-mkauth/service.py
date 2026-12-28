#!/usr/bin/env python3
"""BRUNO FONTES – NETWORK CONSULTING."""
import contextlib
import datetime as dt
import hashlib
import hmac
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import socketserver
import sqlite3
import sys
import threading
import time
import uuid
import zipfile

import telegram
import transport

DATA = Path("/var/lib/mka-backup-rede")
CONFIG = Path("/etc/mka-backup-rede")
SECRET = ("password", "token")
OPS = ("backup", "connection", "verify", "send", "telegram_test", "preview")
ARCHIVE_NAME = re.compile(r"(?:mka-[0-9a-f]{32}|[A-Za-z0-9][A-Za-z0-9._-]{0,59})\.zip(?:\.age)?")
VERSION = "0.1.0-rc.1"
BRIDGE_PORT = 37641
TOKEN = r"\d{5,20}:[A-Za-z0-9_-]{20,150}"
HOST = r"(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?"


def db():
    conn = sqlite3.connect(str(DATA / "state.sqlite3"), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
      CREATE TABLE IF NOT EXISTS devices(id TEXT PRIMARY KEY, info TEXT NOT NULL,
          secret BLOB NOT NULL, last_slot TEXT, imported INTEGER DEFAULT 0);
      CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, device TEXT NOT NULL,
          operation TEXT NOT NULL, source TEXT NOT NULL, created INTEGER NOT NULL,
          state TEXT NOT NULL DEFAULT 'queued', result TEXT, finished INTEGER);
      CREATE UNIQUE INDEX IF NOT EXISTS jobs_live ON jobs(device,operation)
          WHERE state IN ('queued','running');
      CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY CHECK(id=1), info TEXT, secret BLOB);
      CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, ts INTEGER, actor TEXT, operation TEXT, target TEXT);
      CREATE TABLE IF NOT EXISTS reveal_attempts(actor TEXT PRIMARY KEY, start INTEGER NOT NULL, count INTEGER NOT NULL);
      CREATE TABLE IF NOT EXISTS notices(device TEXT PRIMARY KEY, condition TEXT NOT NULL, notified INTEGER NOT NULL);
      CREATE TABLE IF NOT EXISTS host_pins(host TEXT PRIMARY KEY, algorithm TEXT NOT NULL, public TEXT NOT NULL);
    """)
    return conn


def cipher():
    from cryptography.fernet import Fernet
    return Fernet((CONFIG / "credentials.key").read_bytes().strip())


def text(value, maximum, required=False):
    if not isinstance(value, str) or len(value) > maximum or re.search(r"[\x00-\x1f\x7f]", value) or (required and not value.strip()):
        raise ValueError("campo_invalido")
    return value


def integer(value, low, high):
    if isinstance(value, bool) or not re.fullmatch(r"\d{1,10}", str(value), re.ASCII):
        raise ValueError("numero_invalido")
    value = int(value)
    if not low <= value <= high:
        raise ValueError("numero_invalido")
    return value


def choice(value, choices):
    if value not in choices:
        raise ValueError("opcao_invalida")
    return value


def destination(data):
    token = text(data.get("token", ""), 180)
    chat = text(data.get("chat", ""), 25)
    if token and not re.fullmatch(TOKEN, token, re.ASCII):
        raise ValueError("token_invalido")
    if chat and not re.fullmatch(r"-?\d{1,24}", chat, re.ASCII):
        raise ValueError("chat_invalido")
    return token, chat


def normalize(data):
    host = text(data.get("host"), 253, True)
    try:
        host = ipaddress.ip_address(host).compressed
    except ValueError:
        if not re.fullmatch(HOST, host) or ".." in host:
            raise ValueError("host_invalido") from None
        host = host.lower()
    hour = text(data.get("time", "02:00"), 5)
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", hour, re.ASCII):
        raise ValueError("horario_invalido")
    token, chat = destination(data)
    key = text(data.get("key", ""), 80)
    if key and not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", key):
        raise ValueError("chave_invalida")
    if data.get("frequency") == "weekly":
        integer(data.get("day", 1), 1, 7)
    return dict(name=text(data.get("name"), 120, True), kind=choice(data.get("kind"), ("routeros", "dude")),
                host=host, port=integer(data.get("port", 22), 1, 65535),
                user=text(data.get("user"), 120, True), password=text(data.get("password", ""), 500),
                token=token, chat=chat, key=key, time=hour, notes=text(data.get("notes", ""), 500),
                frequency=choice(data.get("frequency", "manual"), ("manual", "daily", "weekly", "monthly", "interval")),
                day=integer(data.get("day", 1), 1, 31), interval=integer(data.get("interval", 60), 15, 10080),
                enabled=data.get("enabled") is True, count=integer(data.get("count", 10), 1, 500),
                days=integer(data.get("days", 30), 1, 3650),
                mode=choice(data.get("mode", "local"), ("local", "telegram", "both")))


def read(row, private=False):
    info = json.loads(row["info"])
    if private:
        info.update(json.loads(cipher().decrypt(row["secret"])))
    return info


def save(conn, key, device, imported=False):
    secret = {field: device.pop(field) for field in SECRET}
    conn.execute("""INSERT INTO devices(id,info,secret,imported) VALUES(?,?,?,?)
                 ON CONFLICT(id) DO UPDATE SET info=excluded.info,secret=excluded.secret""",
                 (key, json.dumps(device), cipher().encrypt(json.dumps(secret).encode()), int(imported)))


def slot(device, now):
    clock = now.strftime("%H:%M")
    today = now.date().isoformat()
    mode = device["frequency"]
    if not device["enabled"] or mode == "manual":
        return None
    if mode == "interval":
        hour, minute = map(int, device["time"].split(":"))
        offset = hour * 60 + minute
        return "i" + str((int(now.timestamp()) // 60 - offset) // device["interval"])
    if mode == "weekly" and (device["day"] > 7 or now.isoweekday() != device["day"]):
        return None
    if mode == "monthly" and now.day != device["day"]:
        return None
    return today if clock >= device["time"] else None


def queue(conn, key, operation, source):
    conn.execute("INSERT OR IGNORE INTO jobs(device,operation,source,created) VALUES(?,?,?,?)",
                 (key, operation, source, int(time.time())))
    return conn.execute("""SELECT id FROM jobs WHERE device=? AND operation=?
        AND state IN ('queued','running')""", (key, operation)).fetchone()["id"]


def next_backup(rows, now):
    candidates = []
    for row in rows:
        device = read(row)
        if row["imported"] or not device["enabled"] or device["frequency"] == "manual":
            continue
        if device["frequency"] == "interval":
            hour, minute = map(int, device["time"].split(":"))
            offset = hour * 60 + minute
            interval = device["interval"]
            current = (int(now.timestamp()) // 60 - offset) // interval
            if row["last_slot"] == "i" + str(current):
                current += 1
            candidates.append(max(int(now.timestamp()), (current * interval + offset) * 60))
            continue
        hour, minute = map(int, device["time"].split(":"))
        for days in range(63):
            date = now.date() + dt.timedelta(days=days)
            clock = dt.datetime.combine(date, dt.time(hour, minute)).astimezone()
            when = slot(device, clock)
            if when and when != row["last_slot"]:
                candidates.append(max(int(clock.timestamp()), int(now.timestamp())))
                break
    return min(candidates, default=None)


def latest(conn, key):
    for row in conn.execute("SELECT id,result FROM jobs WHERE device=? AND operation='backup' AND result IS NOT NULL ORDER BY id DESC", (key,)):
        info = json.loads(row["result"])
        name = info.get("file", "")
        if ARCHIVE_NAME.fullmatch(name) and (DATA / "archives" / name).is_file():
            return row["id"], info, DATA / "archives" / name
    raise transport.BackupError("sem_backup")


def get_settings(conn, private=False):
    row = conn.execute("SELECT * FROM settings WHERE id=1").fetchone()
    return read(row, private) if row else {}


def telegram_destination(conn, device):
    defaults = get_settings(conn, True)
    token = device.get("token") or defaults.get("token")
    chat = device.get("chat") or defaults.get("chat")
    if not token or not chat:
        raise transport.BackupError("telegram_nao_configurado")
    return token, chat


def send_archive(conn, device, result, path):
    token, chat = telegram_destination(conn, device)
    stamp = dt.datetime.fromtimestamp(result["timestamp"])
    display_name = result.get("device_name") or device["name"]
    size = f'{path.stat().st_size / 1024:.1f}'.replace(".", ",")
    credentials = (f'\n\n🔐 Credenciais: campos presentes ({result["fields"]}); completude não auditada'
                   if device["kind"] == "routeros" else "")
    summary = {"gerado": "✅ Exportação da base The Dude gerada",
               "parcial": "⚠️ Backup parcial",
               "credenciais_nao_verificadas": "✅ RSC + backup binário gerados"}[result["status"]]
    device_type = "ROUTEROS" if device["kind"] == "routeros" else "THE DUDE"
    document_name = result.get("document_name") or f"{display_name}-{stamp:%Y%m%d-%H%M%S}.zip"
    caption = (f'💾 {device_type} - {display_name}\n\n'
               f'📅 Backup: {stamp:%d/%m/%Y}\n\n🕐 Horário: {stamp:%H:%M:%S}\n\n'
               f'📦 Arquivo: {document_name}\n\n📊 Tamanho: {size} KB\n\n'
               f'⚙️ RouterOS: {result["version"]}\n\n{summary}{credentials}')
    result["telegram_parts"] = telegram.send_path(token, chat, caption, path, document_name)
    result["telegram_manifest"] = None
    result["document_name"] = document_name
    result["device_name"] = display_name
    result["delivery_format"] = "zip"


def checksum(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024**2), b""):
            digest.update(chunk)
    return digest.hexdigest()


def operate(conn, key, operation, device):
    if operation == "preview":
        device = dict(device, mode="local")
        operation = "backup"
    if operation == "telegram_test":
        token, chat = telegram_destination(conn, device)
        telegram.api(token, "getMe")
        telegram.api(token, "getChat", {"chat_id": chat})
        telegram.api(token, "sendMessage", {"chat_id": chat, "text": "✅ Integração Backup MikroTik e The Dude validada."})
        return {"status": "ok"}
    if operation == "send":
        job_id, info, path = latest(conn, key)
        send_archive(conn, device, info, path)
        info["delivery"] = "enviado"
        conn.execute("UPDATE jobs SET result=? WHERE id=?", (json.dumps(info), job_id))
        if device["mode"] == "telegram":
            path.unlink()
        return {"status": "ok", "delivery": "enviado"}
    if operation == "verify":
        _, info, path = latest(conn, key)
        if checksum(path) != info.get("sha256"):
            raise transport.BackupError("integridade")
        return {"status": "ok", "integrity": "sha256_ok", "file": path.name}
    if device["key"]:
        device["key_path"] = str(CONFIG / "ssh" / device["key"])
    pin = conn.execute("SELECT algorithm,public FROM host_pins WHERE host=?", (transport.host_label(device),)).fetchone() if "host" in device else None
    if pin:
        device["host_pin"] = tuple(pin)
    if operation == "backup" and shutil.disk_usage(DATA).free < transport.MIN_FREE:
        raise transport.BackupError("espaco")
    if operation == "backup":
        settings = get_settings(conn)
        used = sum(path.stat().st_size for path in (DATA / "archives").iterdir() if ARCHIVE_NAME.fullmatch(path.name))
        if used >= settings.get("limit_mb", 10240) * 1024**2:
            raise transport.BackupError("limite_armazenamento")
    with transport.connect(device, CONFIG / "known_hosts") as client:
        version = transport.probe(client)
        if operation == "connection":
            if device["kind"] == "dude":
                transport.command(client, ":put [/dude get enabled]", "dude_incompativel")
            return {"status": "ok", "version": version}
        work = DATA / "staging" / uuid.uuid4().hex
        work.mkdir(mode=0o700)

        def preserve(path):
            pending = path # local ZIP stays readable and Telegram accepts it directly.
            archive_name = device.get("archive_name")
            target = DATA / "archives" / archive_name if archive_name else DATA / "archives" / pending.name
            pending.chmod(0o600)
            with pending.open("rb") as stream:
                os.fsync(stream.fileno())
            if pending != target:
                os.replace(pending, target) # persist ZIP without forced age.
            directory = os.open(target.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
            return target

        path, status, fields, warnings = transport.archive(client, device, version, work, preserve)
        shutil.rmtree(work)
    display_name = device.get("display_name") or device.get("name")
    result = dict(status=status, fields=fields, version=version, warnings=warnings, file=path.name,
                  device_name=display_name, document_name=path.name,
                  sha256=checksum(path), size=path.stat().st_size, timestamp=int(time.time()),
                  integrity="crc_ok", delivery="local") # save metadata after archive verification.
    if device["mode"] in ("both", "telegram"):
        try:
            send_archive(conn, device, result, path)
            result["delivery"] = "enviado"
        except transport.BackupError as exc:
            result["delivery"] = str(exc)
    return result


def clean(conn, key, device):
    count = 0
    for row in conn.execute("SELECT result FROM jobs WHERE device=? AND operation='backup' AND result IS NOT NULL ORDER BY id DESC", (key,)):
        result = json.loads(row["result"])
        name = result.get("file", "")
        if not ARCHIVE_NAME.fullmatch(name):
            continue
        path = DATA / "archives" / name
        if not path.is_file() or result["delivery"] not in ("enviado", "local"):
            continue
        count += 1
        if (device["mode"] == "telegram" and result["delivery"] == "enviado") or count > device["count"] or time.time() - result["timestamp"] > device["days"] * 86400:
            path.unlink()


def prune_history(conn):
    cutoff = int(time.time()) - get_settings(conn).get("history_days", 120) * 86400
    for job in conn.execute("SELECT id,result FROM jobs WHERE finished<?", (cutoff,)):
        result = json.loads(job["result"] or "{}")
        name = result.get("file", "")
        if ARCHIVE_NAME.fullmatch(name) and (DATA / "archives" / name).exists():
            continue
        conn.execute("DELETE FROM jobs WHERE id=?", (job["id"],))
    conn.execute("DELETE FROM audit WHERE ts<?", (cutoff,))


def notify(conn, key, device, result):
    if device["mode"] not in ("both", "telegram") or not (CONFIG / "recipients").is_file():
        return
    previous = conn.execute("SELECT condition,notified FROM notices WHERE device=?", (key,)).fetchone()
    delivery = result.get("delivery", "")
    status = result["status"]
    message = ""
    if delivery.startswith("telegram_"):
        condition, message = "envio", "⚠️ Falha no envio ao Telegram. Confira o histórico do addon."
    elif status == "parcial":
        condition = "parcial"
        # A legenda do arquivo já comunica a execução parcial.
    elif status in ("gerado", "credenciais_nao_verificadas"):
        condition = "ok"
        if previous and previous["condition"] != "ok":
            message = "✅ Backup voltou a ser gerado. Confira no histórico o resultado da integridade e das credenciais."
    else:
        condition, message = "falha", "❌ Falha de backup. Confira o histórico do addon."
    now = int(time.time())
    if previous and previous["condition"] == condition and now - previous["notified"] < 86400:
        return
    conn.execute("INSERT OR REPLACE INTO notices VALUES(?,?,?)", (key, condition, now))
    conn.commit()
    if message:
        try:
            token, chat = telegram_destination(conn, device)
            telegram.api(token, "sendMessage", {"chat_id": chat, "text": f'{device["name"]}\n\n{message}'})
        except transport.BackupError:
            return


def tick(conn, diagnostics_only=False):
    import fcntl
    with (DATA / "worker.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        (DATA / "heartbeat").touch()
        marker = DATA / "history-prune"
        if not diagnostics_only and (not marker.exists() or time.time() - marker.stat().st_mtime > 86400):
            for current in conn.execute("SELECT * FROM devices WHERE imported=0"):
                clean(conn, current["id"], read(current))
            for work in (DATA / "staging").iterdir():
                if work.is_dir() and re.fullmatch(r"[0-9a-f]{32}", work.name) and time.time() - work.stat().st_mtime > 86400:
                    try:
                        work.rmdir()
                    except OSError:
                        continue
            prune_history(conn)
            conn.commit()
            marker.touch()
        scope = " AND operation='connection'" if diagnostics_only else ""
        conn.execute("UPDATE jobs SET state='failed',finished=?,result=? WHERE state='running'" + scope,
                     (int(time.time()), '{"status":"interrompido"}'))
        if not diagnostics_only:
            for row in conn.execute("SELECT * FROM devices"):
                device = read(row)
                when = slot(device, dt.datetime.now().astimezone())
                if when and row["last_slot"] != when and not row["imported"]:
                    queue(conn, row["id"], "backup", "automatico")
                    conn.execute("UPDATE devices SET last_slot=? WHERE id=?", (when, row["id"]))
        conn.commit()
        row = conn.execute("SELECT * FROM jobs WHERE state='queued'" + scope + " ORDER BY id LIMIT 1").fetchone()
        if not row:
            return
        start = time.time()
        conn.execute("UPDATE jobs SET state='running' WHERE id=?", (row["id"],))
        conn.commit()
        current = conn.execute("SELECT * FROM devices WHERE id=?", (row["device"],)).fetchone()
        try:
            if not current:
                raise transport.BackupError("equipamento_removido")
            device = read(current, True)
            if row["operation"] == "backup" and (not device["enabled"] or current["imported"]):
                raise transport.BackupError("equipamento_inativo_ou_migracao_pendente")
            if row["operation"] == "preview" and not current["imported"]:
                raise transport.BackupError("equipamento_fora_de_quarentena")
            result = operate(conn, row["device"], row["operation"], device)
            state = "done"
        except transport.BackupError as exc:
            result, state = {"status": str(exc)}, "failed"
        except (OSError, ValueError, zipfile.BadZipFile):
            result, state = {"status": "falha_local"}, "failed"
        result["duration"] = round(time.time() - start, 2)
        conn.execute("UPDATE jobs SET state=?,result=?,finished=? WHERE id=?",
                     (state, json.dumps(result), int(time.time()), row["id"]))
        conn.commit()
        if current and state == "done" and row["operation"] == "backup":
            clean(conn, row["device"], device)
        if current and row["operation"] == "backup" and result["status"] != "equipamento_inativo_ou_migracao_pendente":
            notify(conn, row["device"], read(current), result)


def api(conn, request):
    action = text(request.get("action"), 32, True)
    key = text(request.get("id", ""), 32)
    row = conn.execute("SELECT * FROM devices WHERE id=?", (key,)).fetchone()
    actor = text(request.get("actor", "CLI"), 255, True)
    if action == "connection_status":
        job = integer(request.get("job"), 1, 2147483647)
        result = conn.execute("SELECT state,result FROM jobs WHERE id=? AND device=? AND operation='connection'", (job, key)).fetchone()
        if not result:
            raise ValueError("teste_ssh_inexistente")
        return {"state": result["state"], "result": json.loads(result["result"] or "{}")}
    if action in ("ssh_key_inspect", "ssh_key_replace"):
        if not row:
            raise ValueError("equipamento_inexistente")
        device = read(row)
        fingerprint = text(request.get("fingerprint", ""), 80)
        if action == "ssh_key_replace" and not re.fullmatch(r"SHA256:[A-Za-z0-9+/]{43}", fingerprint):
            raise ValueError("impressao_digital_invalida")
        candidate = transport.observed_key(device)
        if action == "ssh_key_inspect":
            return {field: candidate[field] for field in ("algorithm", "fingerprint")}
        if not hmac.compare_digest(candidate["fingerprint"], fingerprint):
            raise ValueError("impressao_digital_divergente")
        conn.execute("BEGIN IMMEDIATE")
        current = conn.execute("SELECT info FROM devices WHERE id=?", (key,)).fetchone()
        host = transport.host_label(device)
        if not current or transport.host_label(read(current)) != host:
            raise ValueError("endereco_ssh_alterado")
        conn.execute("INSERT OR REPLACE INTO host_pins VALUES(?,?,?)", (host, candidate["algorithm"], candidate["public"]))
        conn.execute("INSERT INTO audit(ts,actor,operation,target) VALUES(?,?,?,?)", (int(time.time()), actor, action, key))
        return {"fingerprint": fingerprint, "job": queue(conn, key, "connection", "manual")}
    if action == "discover":
        token = text(request.get("token", ""), 180) or get_settings(conn, True).get("token", "")
        if not re.fullmatch(TOKEN, token, re.ASCII):
            raise ValueError("token_invalido")
        updates = telegram.api(token, "getUpdates", {"limit": 100, "timeout": 0})
        chats = {}
        for update in updates if isinstance(updates, list) else []:
            message = update.get("message") or update.get("channel_post") or {}
            chat = message.get("chat", {})
            identifier = chat.get("id")
            if isinstance(identifier, int):
                chats[str(identifier)] = str(chat.get("title") or chat.get("first_name") or identifier)
        conn.execute("INSERT INTO audit(ts,actor,operation,target) VALUES(?,?,?,?)", (int(time.time()), actor, action, ""))
        return {"chats": chats}
    if action == "status":
        jobs = [dict(row) for row in conn.execute("SELECT * FROM jobs ORDER BY id DESC LIMIT 300")]
        for job in jobs:
            job["result"] = json.loads(job["result"] or "{}")
        rows = list(conn.execute("SELECT * FROM devices ORDER BY json_extract(info,'$.name')"))
        devices = []
        for row in rows:
            record = read(row)
            private = read(row, True)
            devices.append(dict(record, id=row["id"], migration_pending=bool(row["imported"]),
                                individual_telegram=bool(private.get("token") and record.get("chat"))))
        stats = dict(conn.execute("SELECT state,count(*) FROM jobs GROUP BY state"))
        backup_status = dict(conn.execute("""SELECT COALESCE(json_extract(result,'$.status'),''), count(*)
            FROM jobs WHERE operation='backup' AND state IN ('done','failed') GROUP BY 1"""))
        failed = conn.execute("SELECT count(*) FROM jobs WHERE operation='backup' AND state='failed'").fetchone()[0]
        unverified = backup_status.get("credenciais_nao_verificadas", 0)
        heartbeat = DATA / "heartbeat"
        timezone_file = Path("/etc/timezone")
        timezone = timezone_file.read_text().strip() if timezone_file.is_file() else ""
        return dict(devices=devices, jobs=jobs, stats=stats, settings=get_settings(conn), version=VERSION,
                    timezone=timezone,
                    next_backup=next_backup(rows, dt.datetime.now().astimezone()),
                    backup_counts=dict(generated=backup_status.get("gerado", 0) + unverified, failed=failed,
                                       partial=backup_status.get("parcial", 0), unverified=unverified),
                    heartbeat=int(heartbeat.stat().st_mtime) if heartbeat.exists() else 0,
                    disk_free=shutil.disk_usage(DATA).free,
                    stored=sum(path.stat().st_size for path in (DATA / "archives").iterdir() if ARCHIVE_NAME.fullmatch(path.name)),
                    known_hosts=(CONFIG / "known_hosts").is_file(), recovery=(CONFIG / "recipients").is_file())
    conn.execute("BEGIN IMMEDIATE")
    job = None
    batch = {}
    if action == "reveal_attempt":
        now = int(time.time())
        attempt = conn.execute("SELECT start,count FROM reveal_attempts WHERE actor=?", (actor,)).fetchone()
        if attempt and now - attempt["start"] < 300:
            if attempt["count"] >= 5:
                raise ValueError("limite_de_tentativas")
            conn.execute("UPDATE reveal_attempts SET count=count+1 WHERE actor=?", (actor,))
        else:
            conn.execute("INSERT OR REPLACE INTO reveal_attempts VALUES(?,?,1)", (actor, now))
        return {}
    if action == "save":
        if key and not row:
            raise ValueError("equipamento_inexistente")
        data = normalize(request["device"])
        if row:
            previous = read(row, True)
            for field in SECRET:
                data[field] = data[field] or previous[field]
        for other in conn.execute("SELECT * FROM devices WHERE id<>?", (key,)):
            peer = read(other)
            fields = ("host", "port", "kind")
            if all(peer[field] == data[field] for field in fields):
                raise ValueError("equipamento_duplicado")
        key = key or uuid.uuid4().hex
        save(conn, key, data)
    elif action == "settings":
        token, chat = destination(request)
        previous = get_settings(conn, True)
        token = token or previous.get("token", "")
        limit = integer(request.get("limit_mb") or previous.get("limit_mb", 10240), 128, 1048576)
        history_days = integer(request.get("history_days") or previous.get("history_days", 120), 1, 3650)
        conn.execute("INSERT OR REPLACE INTO settings VALUES(1,?,?)",
                     (json.dumps(dict(chat=chat, token_set=bool(token), limit_mb=limit, history_days=history_days)),
                      cipher().encrypt(json.dumps(dict(token=token)).encode())))
    elif action == "reveal":
        if row:
            device = read(row, True)
            output = {field: device.get(field, "") for field in (*SECRET, "user", "chat")}
        else:
            if key:
                raise ValueError("equipamento_inexistente")
            configured = get_settings(conn, True)
            output = {field: configured.get(field, "") for field in ("token", "chat")}
        conn.execute("DELETE FROM reveal_attempts WHERE actor=?", (actor,))
        conn.execute("INSERT INTO audit(ts,actor,operation,target) VALUES(?,?,?,?)", (int(time.time()), actor, action, key))
        return output
    elif action == "all":
        eligible = [current["id"] for current in conn.execute("SELECT * FROM devices WHERE imported=0")
                    if read(current)["enabled"]]
        if not eligible:
            raise ValueError("nenhum_equipamento_ativo_para_backup")
        before = conn.total_changes
        for device_id in eligible:
            queue(conn, device_id, "backup", "manual")
        added = conn.total_changes - before
        batch = {"added": added, "already_pending": len(eligible) - added}
    elif action == "reorganize":
        rows = list(conn.execute("SELECT * FROM devices WHERE imported=0 ORDER BY id"))
        if len(rows) > 1320:
            raise ValueError("limite_equipamentos")
        for index, current in enumerate(rows):
            info = read(current)
            if info["frequency"] != "manual":
                info["time"] = f"{2 + index // 60:02}:{index % 60:02}"
                conn.execute("UPDATE devices SET info=? WHERE id=?", (json.dumps(info), current["id"]))
    else:
        if not row:
            raise ValueError("equipamento_inexistente")
        if action == "remove":
            if request.get("confirm") is not True:
                raise ValueError("confirmacao_necessaria")
            if conn.execute("SELECT 1 FROM jobs WHERE device=? AND state IN ('queued','running')", (key,)).fetchone():
                raise ValueError("operacao_em_andamento")
            conn.execute("DELETE FROM devices WHERE id=?", (key,))
        elif action == "toggle":
            if row["imported"]:
                raise ValueError("migracao_pendente")
            info = read(row)
            info["enabled"] = not info["enabled"]
            conn.execute("UPDATE devices SET info=? WHERE id=?", (json.dumps(info), key))
        elif action in OPS:
            if row["imported"] and action not in ("connection", "preview"):
                raise ValueError("migracao_pendente")
            if action == "preview" and not row["imported"]:
                raise ValueError("equipamento_fora_de_quarentena")
            job = queue(conn, key, action, "manual")
        else:
            raise ValueError("acao_invalida")
    conn.execute("INSERT INTO audit(ts,actor,operation,target) VALUES(?,?,?,?)", (int(time.time()), actor, action, key))
    return {"id": key, "job": job, **batch}


def dispatch(payload):
    try:
        with db() as conn:
            return dict(ok=True, **api(conn, json.loads(payload)))
    except (KeyError, TypeError, ValueError, sqlite3.Error, OSError, transport.BackupError) as exc:
        message = str(exc)
        if not re.fullmatch("[a-z_]{3,65}", message):
            message = "erro_interno"
        return dict(ok=False, error=message)


def bridge():
    import fcntl

    class Request(socketserver.StreamRequestHandler):
        def handle(self):
            self.connection.settimeout(4)
            try:
                nonce = self.rfile.readline(66).rstrip(b"\n")
                if not re.fullmatch(rb"[a-f0-9]{64}", nonce):
                    return
                proof = hmac.new(secret, nonce, hashlib.sha256).hexdigest().encode()
                self.wfile.write(proof + b"\n")
                key = self.rfile.readline(66).rstrip(b"\n")
                if not hmac.compare_digest(key, secret):
                    return
                payload = self.rfile.readline(32770)
                if len(payload) > 32769 or not payload.endswith(b"\n"):
                    return
                self.wfile.write(json.dumps(dispatch(payload)).encode() + b"\n")
            except OSError:
                return

    class Server(socketserver.TCPServer):
        allow_reuse_address = True

    def run_diagnostics():
        while True:
            try:
                with contextlib.closing(db()) as conn:
                    pending = conn.execute("SELECT 1 FROM jobs WHERE state='queued' AND operation='connection' LIMIT 1").fetchone()
                    if pending:
                        tick(conn, diagnostics_only=True)
            except (sqlite3.Error, OSError):
                pass
            time.sleep(1)

    with (DATA / "bridge.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        secret = (CONFIG / "bridge.key").read_bytes().strip()
        if not re.fullmatch(rb"[a-f0-9]{64}", secret):
            raise ValueError("chave_da_ponte_invalida")
        with Server(("127.0.0.1", BRIDGE_PORT), Request) as server:
            pid = DATA / "bridge.pid"
            pid.write_text(str(os.getpid()))
            threading.Thread(target=run_diagnostics, daemon=True, name="ssh-diagnostics").start()
            server.serve_forever()


def stop_bridge():
    import signal
    file = DATA / "bridge.pid"
    if not file.is_file():
        return
    pid = int(file.read_text())
    command = Path(f"/proc/{pid}/cmdline")
    if command.is_file() and command.read_bytes().split(b"\0")[-3:-1] == [
        b"/usr/local/lib/mka-backup-rede/entry.py", b"bridge"
    ]:
        os.kill(pid, signal.SIGTERM)
    file.unlink()


def main():
    os.umask(0o077)
    try:
        if sys.argv[1:] == ["bridge"]:
            bridge()
            return
        if sys.argv[1:] == ["bridge-stop"]:
            stop_bridge()
            return
        with db() as conn:
            if sys.argv[1:] in (["tick"], ["diagnose"]):
                tick(conn, diagnostics_only=sys.argv[1] == "diagnose")
                return
            if sys.argv[1:]:
                raise ValueError("argumento_invalido")
            payload = sys.stdin.buffer.read(32769)
            if len(payload) > 32768:
                raise ValueError("limite_da_requisicao")
            result = api(conn, json.loads(payload))
        print(json.dumps(dict(ok=True, **result)))
    except (KeyError, TypeError, ValueError, sqlite3.Error, OSError, transport.BackupError) as exc:
        message = str(exc)
        if not re.fullmatch("[a-z_]{3,65}", message):
            message = "erro_interno"
        print(json.dumps(dict(ok=False, error=message)))
        sys.exit(1)


if __name__ == "__main__":
    main()
