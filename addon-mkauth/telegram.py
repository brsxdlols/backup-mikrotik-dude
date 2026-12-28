"""BRUNO FONTES – NETWORK CONSULTING."""
import http.client
import json
import time
import uuid

from transport import BackupError


MAX_SINGLE = 49_000_000
PART_SIZE = 48_000_000


def split(path, directory, part_size=PART_SIZE):
    '''Divide um arquivo em partes de tamanho seguro. Retorna lista de Path.'''
    directory.mkdir(parents=True, exist_ok=True)
    size = path.stat().st_size
    if size <= MAX_SINGLE:
        return [path]
    parts = []
    index = 1
    total = (size + part_size - 1) // part_size
    with path.open("rb") as source:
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
    import hashlib
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024**2), b""):
            digest.update(chunk)
    return {
        "file": path.name,
        "size": path.stat().st_size,
        "sha256": digest.hexdigest(),
        "parts": [{"name": part.name, "size": part.stat().st_size,
                   "sha256": hashlib.sha256(part.read_bytes()).hexdigest()} for part in parts],
    }


def api(token, method, fields=None, path=None):
    fields = fields or {}
    if path and path.stat().st_size > MAX_SINGLE:
        raise BackupError("telegram_tamanho")
    for attempt in range(3):
        connection = http.client.HTTPSConnection("api.telegram.org", timeout=30)
        try:
            url = "/bot" + token + "/" + method
            if path:
                boundary = uuid.uuid4().hex
                prefix = "".join(
                    f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'
                    for key, value in fields.items()
                ) + (f'--{boundary}\r\nContent-Disposition: form-data; name="document"; '
                     f'filename="{path.name}"\r\nContent-Type: application/octet-stream\r\n\r\n')
                head, tail = prefix.encode(), f"\r\n--{boundary}--\r\n".encode()
                connection.putrequest("POST", url)
                connection.putheader("Content-Type", "multipart/form-data; boundary=" + boundary)
                connection.putheader("Content-Length", str(len(head) + path.stat().st_size + len(tail)))
                connection.endheaders()
                connection.send(head)
                with path.open("rb") as stream:
                    connection.send(stream)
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
            if response.status >= 500 and attempt < 2 and not path:
                time.sleep(2 ** attempt)
                continue
        except (OSError, ValueError, http.client.HTTPException):
            pass
        finally:
            connection.close()
        break
    raise BackupError("telegram_envio_indeterminado" if path else "telegram_api")
