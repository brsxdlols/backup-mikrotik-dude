"""BRUNO FONTES – NETWORK CONSULTING."""
import os
import base64
import hashlib
import re
import shutil
import subprocess
import time
import uuid
import zipfile
import socket

MIN_FREE = 128 * 1024**2
ERROR = re.compile(rb"(?im)^\s*(?:#\s*error exporting|failure:|syntax error|bad command|expected end|not enough permissions|permission denied|input does not match|expected command|action timed out)")
VERSION = re.compile(rb"(?m)^([67]\.\d+(?:\.\d+)?(?:[a-z]+\d+)?)(?: \([a-z-]+\))?\s*$")
FIELD = re.compile(rb'(?:^|\s)(?:password|secret|ipsec-secret|private-key|passphrase|[\w-]+preshared-key|[\w-]+pre-shared-key)=(?:"[^"\r\n]+"|[^"\s][^\s]*)')


class BackupError(Exception):
    pass


def host_label(device):
    return device["host"] if device["port"] == 22 else f'[{device["host"]}]:{device["port"]}'


def observed_key(device):
    import paramiko

    try:
        with socket.create_connection((device["host"], device["port"]), timeout=5) as connection:
            with paramiko.Transport(connection) as session:
                session.banner_timeout = 5
                session.start_client(timeout=6)
                key = session.get_remote_server_key()
                digest = base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode().rstrip("=")
                return {"algorithm": key.get_name(), "fingerprint": "SHA256:" + digest, "public": key.get_base64()}
    except (OSError, EOFError, paramiko.SSHException):
        raise BackupError("ssh_chave_nao_obtida") from None


def connect(device, known_hosts):
    import paramiko

    for attempt in range(3):
        client = paramiko.SSHClient()
        try:
            host = host_label(device)
            if "host_pin" in device:
                algorithm, public = device["host_pin"]
                key = paramiko.PKey.from_type_string(algorithm, base64.b64decode(public, validate=True))
                client.get_host_keys().add(host, algorithm, key)
            else:
                client.load_host_keys(str(known_hosts))
            if not client.get_host_keys().lookup(host):
                client.close()
                raise BackupError("chave_ssh_do_equipamento_pendente")
            client.connect(device["host"], port=device["port"], username=device["user"],
                           password=device.get("password") or None,
                           key_filename=device.get("key_path") or None,
                           allow_agent=False, look_for_keys=False, timeout=15,
                           banner_timeout=15, auth_timeout=15, channel_timeout=15)
            return client
        except (OSError, EOFError):
            client.close()
            if attempt < 2:
                time.sleep(2 ** attempt)
        except paramiko.BadHostKeyException:
            client.close()
            raise BackupError("ssh_chave_alterada") from None
        except paramiko.AuthenticationException:
            client.close()
            raise BackupError("ssh_autenticacao") from None
        except paramiko.SSHException:
            client.close()
            raise BackupError("ssh_negociacao") from None
    raise BackupError("ssh_conexao")


def command(client, script, error="geracao"):
    channel = client.get_transport().open_session(timeout=15)
    try:
        channel.set_combine_stderr(True)
        channel.settimeout(15)
        channel.exec_command(script)
        data = bytearray()
        deadline = time.monotonic() + 240
        while time.monotonic() < deadline:
            if channel.recv_ready():
                data.extend(channel.recv(4096))
                if len(data) > 65536:
                    raise BackupError(error)
            elif channel.exit_status_ready():
                if channel.recv_exit_status() or ERROR.search(data):
                    raise BackupError(error)
                return bytes(data).strip()
            else:
                time.sleep(0.05)
    except (OSError, EOFError):
        raise BackupError(error) from None
    finally:
        channel.close()
    raise BackupError(error)


def probe(client):
    match = VERSION.fullmatch(command(client, ":put [/system resource get version]", "versao"))
    if not match:
        raise BackupError("versao")
    return match[1].decode("ascii")


def sensitive_policy(client, username):
    if not re.fullmatch(r"[A-Za-z0-9_.@-]{1,120}", username):
        return False
    try:
        policies = command(client, ':put [/user group get [/user get [/user find where name="'
                           + username + '"] group] policy]', "politica_ssh")
    except BackupError:
        return False
    return b"sensitive" in re.split(rb"[\s,;]+", policies)


def download(client, work, filename):
    # RouterOS implements legacy SCP. The remote name is generated locally.
    channel = client.get_transport().open_session(timeout=15)
    deadline = time.monotonic() + 240

    def receive(size):
        if time.monotonic() >= deadline:
            raise BackupError("transferencia")
        result = channel.recv(size)
        if not result:
            raise BackupError("transferencia")
        return result

    try:
        channel.settimeout(15)
        channel.exec_command("scp -f " + filename)
        channel.sendall(b"\0")
        header = bytearray()
        while not header.endswith(b"\n") and len(header) < 512:
            header.extend(receive(1))
        match = re.fullmatch(rb"C[0-7]{4} ([1-9][0-9]{0,11}) ([a-z0-9.-]+)\n", header)
        if not match or match[2] != filename.encode():
            raise BackupError("transferencia")
        size = int(match[1])
        if shutil.disk_usage(work).free < size * 3 + MIN_FREE:
            raise BackupError("espaco")
        path = work / filename
        channel.sendall(b"\0")
        with path.open("xb") as stream:
            while size:
                chunk = receive(min(size, 65536))
                stream.write(chunk)
                size -= len(chunk)
            if receive(1) != b"\0":
                raise BackupError("transferencia")
            stream.flush()
            import os
            os.fsync(stream.fileno())
        channel.sendall(b"\0")
        return path
    except (OSError, EOFError):
        raise BackupError("transferencia") from None
    finally:
        channel.close()


def export_status(path):
    with path.open("rb") as stream:
        first = stream.readline(1024)
        if b"RouterOS" not in first or not first.startswith(b"#"):
            return "export_invalido", 0
        count = 0
        last = b""
        for line in stream:
            if ERROR.search(line):
                return "export_invalido", 0
            count += len(FIELD.findall(line))
            last = line
        if not last.endswith(b"\n") or last.rstrip().endswith(b"\\"):
            return "export_invalido", count
        return "credenciais_nao_verificadas", count


def archive(client, device, version, work, preserve):
    name = "mka-" + uuid.uuid4().hex
    status, count, failures = "gerado", 0, []
    configured_name = device.get("name", "RouterOS")
    device_name = configured_name if isinstance(configured_name, str) else "RouterOS"
    device_name = re.sub(r"[^A-Za-z0-9._-]+", "-", device_name).strip(".-_")[:60] or "RouterOS"
    # Remote artifact names remain conservative; display identity is read after exports.
    if device["kind"] == "dude":
        command(client, ":put [/dude get enabled]", "dude_incompativel")
        specs = [(".db", '/dude export-db backup-file="' + name + '.db"')]
    else:
        export = "/export show-sensitive" if version.startswith("7.") else "/export"
        specs = [(".rsc", export + " file=" + name),
                 (".backup", "/system backup save name=" + name)]
        if not sensitive_policy(client, device["user"]):
            specs.pop(0)
            failures.append("politica_sensitive_nao_confirmada")
    transferred = []
    for extension, script in specs:
        try:
            command(client, script)
            for attempt in range(3):
                try:
                    path = download(client, work, name + extension)
                    break
                except BackupError as exc:
                    if str(exc) != "transferencia" or attempt == 2:
                        raise
                    incomplete = work / (name + extension)
                    if incomplete.exists():
                        incomplete.unlink()
                    time.sleep(2 ** attempt)
            transferred.append(path)
            if extension == ".rsc":
                status, count = export_status(path)
        except BackupError as exc:
            failures.append(str(exc))
    if not transferred:
        raise BackupError(failures[0])
    if failures or status == "export_invalido":
        status = "parcial"
    try:
        identity_bytes = command(client, ":put [/system identity get name]", "identity")
        identity = identity_bytes.decode("utf-8", "replace") if isinstance(identity_bytes, bytes) else ""
        if identity.strip():
            device_name = re.sub(r"[^A-Za-z0-9._-]+", "-", identity.strip()).strip(".-_")[:60] or device_name
    except BackupError:
        pass
    timestamp = time.strftime("%Y%m%d-%H%M%S")
    target = work / (name + ".zip")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zipped:
        for path in transferred:
            zipped.write(path, device_name + "-" + timestamp + path.suffix)
    with zipfile.ZipFile(target) as zipped:
        if zipped.testzip() is not None:
            raise BackupError("integridade") # validate renamed ZIP members.
    device["display_name"] = device_name
    device["archive_name"] = f"{device_name}-{timestamp}.zip"
    result = preserve(target) # saved and CRC-checked archive.
    for path in transferred:
        try:
            command(client, '/file remove [find where name="' + path.name + '"]', "limpeza_remota")
        except BackupError:
            failures.append("limpeza_remota")
    return result, status, count, failures


def age(source, target, argument, key):
    mode = ["-d"] if argument == "-i" else []
    try:
        subprocess.run([os.environ.get("MKA_REDE_AGE", "age")] + mode + [argument, str(key), "-o", str(target), str(source)],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=True, timeout=600)
    except (OSError, subprocess.SubprocessError):
        raise BackupError("criptografia") from None
