"""BRUNO FONTES – NETWORK CONSULTING."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import uuid

from transport import BackupError

MAX_SINGLE = 49_000_000
PART_SIZE = 48_000_000


def split(path, directory, part_size=PART_SIZE):
    """Divide arquivo em partes seguras com memória limitada."""
    directory.mkdir(parents=True, exist_ok=True)
    if path.stat().st_size <= MAX_SINGLE:
        return [path]
    parts = []
    with path.open("rb") as source:
        index = 1
        while True:
            chunk = source.read(part_size)
            if not chunk:
                break
            part = directory / f"{path.name}.part{index:03d}"
            part.write_bytes(chunk)
            parts.append(part)
            index += 1
    return parts


def manifest(path, parts):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024**2), b""):
            digest.update(chunk)
    return {"file": path.name, "size": path.stat().st_size, "sha256": digest.hexdigest(),
            "parts": [{"name": part.name, "size": part.stat().st_size,
                       "sha256": hashlib.sha256(part.read_bytes()).hexdigest()} for part in parts]}


def age_identity():
    configured = os.environ.get("MKA_REDE_AGE_IDENTITY")
    if configured:
        return Path(configured)
    candidates = (Path("/etc/mka-backup-rede/identity"), Path("/etc/mka-backup-rede/age-identity"))
    return next((candidate for candidate in candidates if candidate.is_file()), candidates[0])


def plain_zip(path):
    """Descriptografa para staging temporário. O arquivo original nunca é alterado."""
    path = Path(path)
    if path.suffix != ".age":
        return path, None
    handle, name = tempfile.mkstemp(prefix="mka-send-", suffix=".zip")
    os.close(handle)
    output = Path(name)
    try:
        subprocess.run([os.environ.get("MKA_REDE_AGE", "age"), "-d", "-i", str(age_identity()),
                        "-o", str(output), str(path)], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=600)
        return output, output
    except (OSError, subprocess.SubprocessError):
        output.unlink(missing_ok=True)
        raise BackupError("descriptografia_indisponivel") from None


def send_path(token, chat, caption, path, document_name=None):
    """Envia ZIP legível; para arquivo age, descriptografa só em temporário."""
    plain, temporary = plain_zip(path)
    document_name = document_name or Path(path).name.removesuffix(".age")
    work = Path(tempfile.mkdtemp(prefix="mka-parts-"))
    try:
        parts = split(plain, work)
        total = len(parts)
        for index, part in enumerate(parts, 1):
            part_caption = caption if total == 1 else f"{caption}\n\nParte {index}/{total}: {part.name}"
            api(token, "sendDocument", {"chat_id": chat, "caption": part_caption,
                "filename": document_name if total == 1 else f"{document_name}.part{index:03d}"}, part)
        return total
    finally:
        for part in work.iterdir():
            if part != plain:
                part.unlink(missing_ok=True)
        work.rmdir()
        if temporary:
            temporary.unlink(missing_ok=True) # remove decrypted ZIP after delivery.


GET_METHODS = {"getMe", "getChat", "getUpdates"}


def api(token, method, fields=None, path=None):
    fields = dict(fields or {})
    if path and path.stat().st_size > MAX_SINGLE:
        raise BackupError("telegram_tamanho")
    for attempt in range(3):
        connection = http.client.HTTPSConnection("api.telegram.org", timeout=30)
        try:
            url = "/bot" + token + "/" + method
            if path:
                boundary = uuid.uuid4().hex
                file_name = fields.pop("filename", path.name)
                prefix = "".join(
                    f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'
                    for key, value in fields.items()
                ) + (f'--{boundary}\r\nContent-Disposition: form-data; name="document"; '
                     f'filename="{file_name}"\r\nContent-Type: application/octet-stream\r\n\r\n')
                head, tail = prefix.encode(), f"\r\n--{boundary}--\r\n".encode()
                connection.putrequest("POST", url)
                connection.putheader("Content-Type", "multipart/form-data; boundary=" + boundary)
                connection.putheader("Content-Length", str(len(head) + path.stat().st_size + len(tail)))
                connection.endheaders()
                connection.send(head)
                with path.open("rb") as stream:
                    while True:
                        chunk = stream.read(1024 * 1024)
                        if not chunk:
                            break
                        connection.send(chunk)
                connection.send(tail)
            else:
                connection.request("POST", url, json.dumps(fields), {"Content-Type": "application/json"})
            response = connection.getresponse()
            result = json.loads(response.read(1_000_000))
            if isinstance(result, dict) and response.status == 200 and result.get("ok") is True:
                return result.get("result")
            if response.status == 429:
                delay = result.get("parameters", {}).get("retry_after", 60)
                if isinstance(delay, int) and 0 < delay <= 15 and attempt < 2:
                    time.sleep(delay)
                    continue
                raise BackupError("telegram_limite")
            if response.status in (401, 403):
                raise BackupError("telegram_autenticacao_ou_permissao")
            if response.status >= 500 and attempt < 2 and method in GET_METHODS:
                time.sleep(2 ** attempt)
                continue
        except (OSError, ValueError, http.client.HTTPException):
            pass
        finally:
            connection.close()
        break
    raise BackupError("telegram_envio_indeterminado" if path else "telegram_api")
