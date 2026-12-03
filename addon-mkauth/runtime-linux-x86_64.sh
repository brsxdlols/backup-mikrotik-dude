#!/bin/bash
set -euo pipefail
umask 022
runtime=/opt/mka-backup-rede-runtime
staging=$(mktemp -d /opt/.mka-backup-rede-runtime.XXXXXXXX)
trap 'rm -rf -- "$staging"' EXIT
if [[ -e "$runtime" ]]; then
  echo "Runtime privado presente: $runtime"
else
  curl --proto '=https' --proto-redir '=https' --retry 2 --max-time 180 -fsSL 'https://github.com/astral-sh/python-build-standalone/releases/download/20261201/cpython-3.12.16%2B20261201-x86_64-unknown-linux-gnu-install_only.tar.gz' -o "$staging/python.tar.gz"
  printf '%s  %s\n' 'ed82eead6b80ced86c75b6c7ecaa204e2dc4cb5b780eea0475f68414595afe55' "$staging/python.tar.gz" | sha256sum -c -
  curl --proto '=https' --proto-redir '=https' --retry 2 --max-time 180 -fsSL 'https://github.com/FiloSottile/age/releases/download/v1.4.0/age-v1.4.0-linux-amd64.tar.gz' -o "$staging/age.tar.gz"
  printf '%s  %s\n' '63d2f666efd5456eff86c956449ecb322f2b6eb6c5a5af4714ebb318650867cd' "$staging/age.tar.gz" | sha256sum -c -
  tar --no-same-owner --no-same-permissions -xzf "$staging/python.tar.gz" -C "$staging"
  tar --no-same-owner --no-same-permissions -xzf "$staging/age.tar.gz" -C "$staging"
  mkdir "$staging/runtime"
  mv -- "$staging/python" "$staging/runtime/python"
  install -d -m 0755 "$staging/runtime/bin"
  install -m 0755 "$staging/age/age" "$staging/age/age-keygen" "$staging/runtime/bin/"
  "$staging/runtime/python/bin/python3" -I -m pip --isolated --disable-pip-version-check install --no-cache-dir --only-binary=:all: 'paramiko==5.1.0' 'cryptography==51.0.0'
  "$staging/runtime/python/bin/python3" -I -c 'import paramiko,cryptography,sqlite3;print("Dependências privadas:", paramiko.__version__,cryptography.__version__,sqlite3.sqlite_version)'
  "$staging/runtime/bin/age" --version
  mv -T -- "$staging/runtime" "$runtime"
fi
