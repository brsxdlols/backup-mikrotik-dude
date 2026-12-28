"""BRUNO FONTES – NETWORK CONSULTING. Fixtures sintéticas."""
import contextlib
import datetime as dt
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import installer
import migration
import service
import telegram
import transport


class Workspace(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def file(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode() if isinstance(content, str) else content)
        return path


class MigratorTests(Workspace):
    def test_manager_inventory_duplicate_and_malicious_cron(self):
        self.file("etc/scripts/mkbkp.sh", "# BACKUP MANAGER V1.6\n")
        self.file("etc/scripts/dudebkp.sh", "# worker\n")
        self.file("etc/scripts/backup-manager.sh", "# menu\n")
        self.file("etc/scripts/backup-telegram.conf", "TOKEN='12345:abcdefghijklmnopqrst'\nCHATID='-42'\n")
        line = '30 6 * * * root /etc/scripts/mkbkp.sh "2001:db8::1" "backup" "synthetic" "2222" &>/dev/null\n'
        self.file("etc/crontab", line + line + line.replace("synthetic", "$(touch forbidden)"))
        profile, devices, issues = migration.inventory(self.root)
        self.assertEqual(profile, ["V2"])
        self.assertEqual([item["issue"] for item in issues], ["agendamento_duplicado", "regra_nao_importavel"])
        device = next(iter(devices.values()))
        self.assertEqual((device["host"], device["port"], device["time"]), ("2001:db8::1", 2222, "06:30"))
        self.assertEqual(device["password"], "synthetic")
        self.assertNotIn("synthetic", json.dumps(issues))

    def test_v3_preserves_individual_schedule(self):
        root = "opt/backup-manager-v3/"
        self.file(root + "clientes/exemplo/telegram.json", '{"token":"12345:abcdefghijklmnopqrst","chat":"-42"}')
        self.file(root + "clientes/exemplo/bng.json",
                  '{"name":"bnG","type":"mikrotik","ip":"192.0.2.5","port":"22","username":"b","password":"fake"}')
        self.file(root + "config/agendamentos/exemplo-bng.json", '{"hour":"04","minute":"07","enabled":true}')
        profile, devices, issues = migration.inventory(self.root)
        self.assertEqual((profile, issues), (["V3"], []))
        device = next(iter(devices.values()))
        self.assertEqual((device["time"], device["frequency"], device["chat"]), ("04:07", "daily", "-42"))

    def test_legacy_no_args(self):
        self.file("etc/scripts/mkbkp.sh", "MK_IP=192.0.2.3\nMK_USER=backup\nMK_PASS='sintetica'\nMK_PORT=2233\n")
        self.file("var/spool/cron/crontabs/root", "15 4 * * 0 /etc/scripts/mkbkp.sh\n")
        profile, devices, issues = migration.inventory(self.root)
        self.assertEqual((profile, issues), (["Legacy"], []))
        result = next(iter(devices.values()))
        self.assertEqual((result["frequency"], result["day"], result["port"]), ("weekly", 7, 2233))

    def test_transaction_aborts_after_first_insert(self):
        from cryptography.fernet import Fernet
        key = self.file("credentials.key", Fernet.generate_key())
        with patch.multiple(service, DATA=self.root, CONFIG=self.root):
            conn = service.db()
            self.addCleanup(conn.close)
            items = [service.normalize(dict(name="Teste", host=f"192.0.2.{value}", user="backup",
                                            kind="routeros", password="synthetic")) for value in (1, 2)]
            original = service.save
            effects = [None, RuntimeError("interrupted")]

            def save(conn, device_id, device, imported):
                effect = effects.pop(0)
                if effect:
                    raise effect
                return original(conn, device_id, device, imported)

            mapping = dict(zip(("routeros|192.0.2.1|22", "routeros|192.0.2.2|22"), items))
            with patch.object(service, "save", side_effect=save), self.assertRaises(RuntimeError):
                with conn:
                    migration.import_devices(conn, mapping)
            self.assertEqual(conn.execute("SELECT count(*) FROM devices").fetchone()[0], 0)
            with conn:
                self.assertEqual(migration.import_devices(conn, mapping), 2)
            with conn:
                self.assertEqual(migration.import_devices(conn, mapping), 0)
            row = conn.execute("SELECT * FROM devices").fetchone()
            self.assertEqual(row["imported"], 1)
            self.assertNotIn(b"synthetic", row["secret"])
            self.assertEqual(service.read(row, True)["password"], "synthetic")
            (self.root / "archives").mkdir()
            visible = service.api(conn, {"action": "status"})["devices"]
            self.assertEqual(len(visible), 2)
            self.assertTrue(all(item["migration_pending"] for item in visible))
            self.assertTrue(all("password" not in item and "token" not in item for item in visible))
            self.assertTrue(key.exists())

    def test_activation_requires_validated_backup_and_disabled_legacy(self):
        from cryptography.fernet import Fernet
        self.file("credentials.key", Fernet.generate_key())
        cron = self.file("etc/crontab", "30 6 * * * root /etc/scripts/mkbkp.sh\n")
        key = "a" * 32
        device = service.normalize(dict(name="Teste", host="192.0.2.3", user="backup", kind="routeros"))
        with patch.multiple(service, DATA=self.root, CONFIG=self.root), contextlib.closing(service.db()) as conn:
            with conn:
                service.save(conn, key, device, imported=True)
            with self.assertRaisesRegex(ValueError, "rotinas antigas"), conn:
                migration.activate(conn, self.root, [key])
            cron.write_text("# revisado\n")
            with self.assertRaisesRegex(ValueError, "validação"), conn:
                migration.activate(conn, self.root, [key])
            archive = self.file("archives/mka-" + "b" * 32 + ".zip.age", b"fixture")
            with conn:
                conn.execute("""INSERT INTO jobs(device,operation,source,created,state,result)
                             VALUES(?, 'preview', 'homologacao', 1, 'done', ?)""",
                             (key, json.dumps(dict(status="gerado", file=archive.name, sha256=service.checksum(archive)))))
            with conn:
                migration.activate(conn, self.root, [key])
            self.assertEqual(conn.execute("SELECT imported FROM devices").fetchone()[0], 0)


class TransportTests(Workspace):
    def test_export_failures_and_truncation(self):
        fixture = self.file("export.rsc", '# mar/12 RouterOS 7.9\n/ppp secret\nadd name=a password="xyz"\n')
        self.assertEqual(transport.export_status(fixture), ("credenciais_nao_verificadas", 1))
        fixture.write_bytes(b'# RouterOS 7.12\n#error exporting "/ip" (timeout)\n')
        self.assertEqual(transport.export_status(fixture)[0], "export_invalido")
        fixture.write_bytes(b"# RouterOS 7.12\n/ppp secret\nadd name=a \\")
        self.assertEqual(transport.export_status(fixture)[0], "export_invalido")

    def test_v7_no_fallback_and_remote_cleanup_after_persistence(self):
        commands = []
        client = object()
        device = dict(kind="routeros", user="backup")

        def command(_, script, error="geracao"):
            commands.append(script)
            if script.startswith("/export"):
                raise transport.BackupError("geracao")

        def download(_, work, name):
            return self.file(name, b"test binary content")

        def storage(path):
            self.assertFalse(any(item.startswith("/file remove") for item in commands))
            with zipfile.ZipFile(path) as archive:
                self.assertIsNone(archive.testzip())
            return path

        with patch.multiple(transport, command=command, download=download, sensitive_policy=Mock(return_value=True)):
            _, status, _, failures = transport.archive(client, device, "7.12", self.root, storage)
        self.assertEqual(status, "parcial")
        self.assertEqual(failures, ["geracao"])
        self.assertTrue(commands[0].startswith("/export show-sensitive file="))
        self.assertEqual(sum(item.startswith("/export") for item in commands), 1)
        self.assertEqual(sum(item.startswith("/file remove") for item in commands), 1)

    def test_failed_persistence_does_not_remove_remote(self):
        with patch.multiple(transport, command=Mock(), sensitive_policy=Mock(return_value=True),
                            download=Mock(side_effect=lambda _, work, name:
                                          self.file(name, b"# RouterOS 6.49\n/interface\n"))):
            with self.assertRaises(transport.BackupError):
                transport.archive(object(), dict(kind="routeros", user="backup"), "6.49", self.root,
                                  Mock(side_effect=transport.BackupError("criptografia")))
            self.assertFalse(any(call.args[1].startswith("/file remove") for call in transport.command.call_args_list))
            self.assertTrue(transport.command.call_args_list[0].args[1].startswith("/export file="))
            self.assertTrue(list(self.root.glob("*.backup")))

    def test_scp_failure_is_partial_after_three_attempts(self):
        def download(_, work, name):
            if name.endswith(".backup"):
                raise transport.BackupError("transferencia")
            return self.file(name, "# RouterOS 6.49\n/interface\n")

        download_mock = Mock(side_effect=download)
        with patch.multiple(transport, command=Mock(), download=download_mock,
                            sensitive_policy=Mock(return_value=True)), patch("transport.time.sleep"):
            _, status, _, warnings = transport.archive(None, dict(kind="routeros", user="backup"), "6.49",
                                                        self.root, lambda result: result)
        self.assertEqual((download_mock.call_count, status, warnings), (4, "parcial", ["transferencia"]))

    def test_ssh_has_three_attempts(self):
        import paramiko
        client = Mock()
        client.connect.side_effect = TimeoutError
        with patch.object(paramiko, "SSHClient", return_value=client), patch("transport.time.sleep"):
            with self.assertRaisesRegex(transport.BackupError, "ssh_conexao"):
                transport.connect(dict(host="192.0.2.4", port=22, user="backup"), self.root / "known_hosts")
        self.assertEqual(client.connect.call_count, 3)


class OperationTests(Workspace):
    def test_global_telegram_destination_is_inherited_by_device(self):
        from cryptography.fernet import Fernet
        self.file("credentials.key", Fernet.generate_key())
        (self.root / "archives").mkdir()
        with patch.multiple(service, DATA=self.root, CONFIG=self.root), contextlib.closing(service.db()) as conn:
            token = "12345:abcdefghijklmnopqrst"
            with conn:
                conn.execute("INSERT INTO settings VALUES(1,?,?)", (
                    json.dumps(dict(chat="-100555", token_set=True, limit_mb=10240, history_days=120)),
                    service.cipher().encrypt(json.dumps(dict(token=token)).encode())))
            device = service.normalize(dict(name="Synthetic", kind="routeros", host="192.0.2.20",
                user="test", frequency="manual", enabled=True, mode="both"))
            self.assertEqual((device["token"], device["chat"]), ("", ""))
            self.assertEqual(service.telegram_destination(conn, device), (token, "-100555"))

    def test_device_form_payload_normalizes_and_keeps_existing_blank_secrets(self):
        from cryptography.fernet import Fernet
        self.file("credentials.key", Fernet.generate_key())
        (self.root / "archives").mkdir()
        with patch.multiple(service, DATA=self.root, CONFIG=self.root), contextlib.closing(service.db()) as conn:
            device_id = "a" * 32 # stable fixture key.
            initial = service.normalize(dict(name="Edge principal", kind="routeros", host="192.0.2.10",
                port="2215", user="mkauth", password="secret-ssh", token="12345:abcdefghijklmnopqrst",
                chat="-100123", frequency="weekly", day="2", time="03:15", interval="60",
                mode="both", count="8", days="30", enabled=True))
            with conn:
                service.save(conn, device_id, initial)
            edited = service.normalize(dict(name="Edge principal", kind="routeros", host="192.0.2.10",
                port="2215", user="mkauth", password="", token="", chat="-100123",
                frequency="weekly", day="3", time="04:20", interval="60", mode="both",
                count="8", days="30", enabled=True))
            with conn:
                previous = service.read(conn.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone(), True)
                for field in service.SECRET:
                    edited[field] = edited[field] or previous[field]
                service.save(conn, device_id, edited)
            stored = service.read(conn.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone(), True)
            self.assertEqual((stored["host"], stored["port"], stored["frequency"], stored["day"], stored["time"]),
                             ("192.0.2.10", 2215, "weekly", 3, "04:20"))
            self.assertEqual(stored["password"], "secret-ssh")
            self.assertEqual(stored["token"], "12345:abcdefghijklmnopqrst")
            self.assertNotIn("password", json.dumps(service.api(conn, {"action":"status"})))
            with self.assertRaisesRegex(ValueError, "equipamento_duplicado"):
                with conn:
                    duplicate = service.normalize(dict(name="Duplicate", kind="routeros", host="192.0.2.10",
                        port="2215", user="other", frequency="manual", enabled=False))
                    service.api(conn, {"action":"save", "device":duplicate})

    def test_saved_device_is_not_rolled_back_when_ssh_test_fails(self):
        from cryptography.fernet import Fernet
        (self.root / "archives").mkdir()
        self.file("credentials.key", Fernet.generate_key())
        with patch.multiple(service, DATA=self.root, CONFIG=self.root), contextlib.closing(service.db()) as conn:
            device_id = "e" * 32
            device = service.normalize(dict(name="Novo roteador", kind="routeros", host="192.0.2.44",
                port="2215", user="backup", password="synthetic", frequency="manual", enabled=False)) # deterministic fixture.
            with conn:
                service.save(conn, device_id, device)
            with conn:
                queued = service.api(conn, {"action":"connection", "id":device_id, "actor":"tester"})
            self.assertEqual(device_id, queued["id"]) # save remains independent of SSH outcome.
            self.assertIsNotNone(conn.execute("SELECT id FROM devices WHERE id=?", (device_id,)).fetchone())
            self.assertEqual(conn.execute("SELECT operation,state FROM jobs WHERE id=?", (queued["job"],)).fetchone()["operation"], "connection")
            with patch.dict(sys.modules, {"fcntl": Mock(LOCK_EX=1, LOCK_NB=2)}), patch("service.operate", side_effect=transport.BackupError("ssh_conexao")):
                service.tick(conn, diagnostics_only=True)
            row = conn.execute("SELECT operation,state,result FROM jobs WHERE id=?", (queued["job"],)).fetchone()
            self.assertEqual((row["operation"], row["state"], json.loads(row["result"])["status"]),
                             ("connection", "failed", "ssh_conexao"))
            self.assertIsNotNone(conn.execute("SELECT id FROM devices WHERE id=?", (device_id,)).fetchone()) # persisted.

    def test_invalid_device_form_values_are_rejected(self):
        base = dict(name="Edge", kind="routeros", host="192.0.2.3", user="backup")
        for update, error in (({"host":"bad host"}, "host_invalido"), ({"port":"0"}, "numero_invalido"),
                              ({"kind":"unknown"}, "opcao_invalida"), ({"frequency":"weekly", "day":"8"}, "numero_invalido")):
            with self.subTest(update=update), self.assertRaisesRegex(ValueError, error):
                service.normalize(dict(base, **update))

    def test_batch_reports_new_and_already_queued_and_skips_quarantine(self):
        from cryptography.fernet import Fernet
        self.file("credentials.key", Fernet.generate_key())
        self.file("recipients", "fixture")
        with patch.multiple(service, DATA=self.root, CONFIG=self.root), contextlib.closing(service.db()) as conn:
            with self.assertRaisesRegex(ValueError, "nenhum_equipamento_ativo"), conn:
                service.api(conn, {"action": "all"})
            with conn:
                for number, pending in ((1, False), (2, True)):
                    device = service.normalize(dict(name="Teste", host=f"192.0.2.{number}", user="backup",
                                                    kind="routeros", enabled=True))
                    service.save(conn, str(number) * 32, device, imported=pending)
            with conn:
                first = service.api(conn, {"action": "all"})
            with conn:
                second = service.api(conn, {"action": "all"})
            self.assertEqual((first["added"], first["already_pending"]), (1, 0))
            self.assertEqual((second["added"], second["already_pending"]), (0, 1))
            self.assertEqual([row["device"] for row in conn.execute("SELECT device FROM jobs")], ["1" * 32])

    def test_host_key_replacement_requires_matching_fingerprint_and_retests(self):
        from cryptography.fernet import Fernet
        self.file("credentials.key", Fernet.generate_key())
        key = "a" * 32
        fingerprint = "SHA256:" + "a" * 43
        candidate = {"algorithm": "ssh-ed25519", "public": "synthetic", "fingerprint": fingerprint}
        with patch.multiple(service, DATA=self.root, CONFIG=self.root), contextlib.closing(service.db()) as conn:
            with conn:
                service.save(conn, key, service.normalize(dict(name="Teste", host="192.0.2.11", user="backup",
                                                               kind="routeros")), imported=True)
            with patch.object(transport, "observed_key", return_value=candidate):
                inspected = service.api(conn, {"action": "ssh_key_inspect", "id": key})
                self.assertEqual(inspected, {"algorithm": "ssh-ed25519", "fingerprint": fingerprint})
                with self.assertRaisesRegex(ValueError, "impressao_digital_divergente"), conn:
                    service.api(conn, {"action": "ssh_key_replace", "id": key, "fingerprint": "SHA256:" + "b" * 43})
                self.assertEqual(conn.execute("SELECT count(*) FROM host_pins").fetchone()[0], 0)
                with conn:
                    result = service.api(conn, {"action": "ssh_key_replace", "id": key, "fingerprint": fingerprint})
            test = service.api(conn, {"action": "connection_status", "id": key, "job": result["job"]})
            self.assertEqual(test["state"], "queued")
            self.assertEqual(conn.execute("SELECT host FROM host_pins").fetchone()["host"], "192.0.2.11")

    def test_diagnostic_worker_only_executes_ssh(self):
        from cryptography.fernet import Fernet
        self.file("credentials.key", Fernet.generate_key())
        (self.root / "archives").mkdir()
        with patch.multiple(service, DATA=self.root, CONFIG=self.root), contextlib.closing(service.db()) as conn:
            self.assertFalse(service.api(conn, {"action": "status"})["recovery"])
            self.assertEqual(conn.execute("SELECT count(*) FROM jobs").fetchone()[0], 0)
            device = service.normalize(dict(name="Teste", host="192.0.2.11", user="backup", kind="routeros"))
            key = "a" * 32
            with conn:
                service.save(conn, key, device, imported=True)
                service.queue(conn, key, "backup", "manual")
            with conn:
                service.api(conn, {"action": "connection", "id": key})
            lock = Mock(LOCK_EX=1, LOCK_NB=2)
            with patch.dict(sys.modules, {"fcntl": lock}), patch("service.operate", return_value={"status": "ok"}) as execute:
                service.tick(conn, diagnostics_only=True)
            self.assertEqual(execute.call_args.args[2], "connection")
            self.assertEqual(dict(conn.execute("SELECT operation,state FROM jobs")), {"backup": "queued", "connection": "done"})

    def test_notification_is_throttled_and_recovery_is_announced(self):
        device = dict(mode="both", name="Roteador sintético")
        self.file("recipients", "fixture")
        with patch.multiple(service, DATA=self.root, CONFIG=self.root), contextlib.closing(service.db()) as conn:
            with patch("service.telegram_destination", return_value=("synthetic", "42")), patch("telegram.api") as send:
                service.notify(conn, "a" * 32, device, {"status": "transferencia"})
                service.notify(conn, "a" * 32, device, {"status": "transferencia"})
                service.notify(conn, "a" * 32, device, {"status": "gerado", "delivery": "enviado"})
                self.assertEqual(send.call_count, 2)
                self.assertIn("Falha", send.call_args_list[0].args[2]["text"])
                self.assertIn("voltou", send.call_args_list[1].args[2]["text"])

    def test_plain_zip_can_be_sent_to_telegram(self):
        archive = self.file("archives/mka-" + "c" * 32 + ".zip", b"synthetic ZIP")
        (self.root / "staging").mkdir()
        with patch.multiple(service, DATA=self.root, CONFIG=self.root), contextlib.closing(service.db()) as conn:
            with patch.multiple(transport, connect=Mock(return_value=contextlib.nullcontext(object())),
                                probe=Mock(return_value="7.12"), archive=Mock(return_value=(archive, "gerado", 0, []))):
                with patch("service.send_archive") as send:
                    result = service.operate(conn, "a" * 32, "backup", dict(key="", mode="telegram"))
            self.assertEqual(result["delivery"], "enviado")
            self.assertTrue(archive.is_file())

    def test_telegram_failure_preserves_age_file_and_records_status(self):
        archive = self.file("archives/mka-" + "a" * 32 + ".zip.age", b"mock encrypted payload")
        (self.root / "staging").mkdir()
        with patch.multiple(service, DATA=self.root, CONFIG=self.root), contextlib.closing(service.db()) as conn:
            with patch.multiple(transport, connect=Mock(return_value=contextlib.nullcontext(object())),
                                probe=Mock(return_value="7.12"), archive=Mock(return_value=(archive, "gerado", 0, []))):
                with patch("service.send_archive", side_effect=transport.BackupError("telegram_api")):
                    result = service.operate(conn, "a" * 32, "backup", dict(key="", mode="telegram"))
            self.assertTrue(archive.is_file())
            self.assertEqual(result["delivery"], "telegram_api")

    def test_rejects_telegram_json_semantic_failure(self):
        response = Mock(status=200)
        response.read.return_value = b'{"ok":false,"description":"fake"}'
        with patch("telegram.http.client.HTTPSConnection") as connection:
            connection.return_value.getresponse.return_value = response
            with self.assertRaisesRegex(transport.BackupError, "telegram_api"):
                telegram.api("12345:synthetic", "getMe")
        response.read.return_value = b'{"ok":true,"result":{"id":42}}'
        with patch("telegram.http.client.HTTPSConnection") as connection:
            connection.return_value.getresponse.return_value = response
            self.assertEqual(telegram.api("12345:synthetic", "getMe"), {"id": 42})

    def test_queue_deduplication_and_weekly_slot(self):
        with patch.object(service, "DATA", self.root), contextlib.closing(service.db()) as conn:
            service.queue(conn, "a" * 32, "backup", "manual")
            service.queue(conn, "a" * 32, "backup", "automatico")
            self.assertEqual(conn.execute("SELECT count(*) FROM jobs").fetchone()[0], 1)
        device = dict(enabled=True, frequency="weekly", day=4, time="06:30")
        self.assertEqual(service.slot(device, dt.datetime(2026, 12, 3, 6, 31)), "2026-12-03")
        self.assertIsNone(service.slot(device, dt.datetime(2026, 12, 4, 6, 31)))

    def test_multipart_split_manifest_and_sha(self):
        source = self.file("big.bin", "x" * 100000)
        with patch.object(telegram, "MAX_SINGLE", 1000):
            parts = telegram.split(source, self.root / "parts", part_size=30000)
        self.assertEqual(len(parts), 4)
        self.assertEqual(sum(part.stat().st_size for part in parts), source.stat().st_size)
        manifest = telegram.manifest(source, parts)
        self.assertEqual(manifest["size"], source.stat().st_size)
        self.assertEqual(len(manifest["parts"]), 4)
        import hashlib
        self.assertEqual(manifest["sha256"], hashlib.sha256(source.read_bytes()).hexdigest())
        for part in manifest["parts"]:
            self.assertTrue(part["size"] > 0)

    def test_routeros_identity_controls_archive_name_and_caption_metadata(self):
        client = object()
        device = {"kind": "routeros", "user": "backup", "name": "IP-DO-CADASTRO"}
        commands = []

        def command_mock(_, script, error="geracao"):
            commands.append(script)
            if script == ":put [/system identity get name]":
                return b"CCR-BORDA-01"

        def download_mock(_, work, name):
            return self.file(name, b"# RouterOS 6.49\n/interface\n")

        saved = {}
        def preserve(path):
            with zipfile.ZipFile(path) as archive:
                saved["crc"] = archive.testzip()
                saved["names"] = sorted(archive.namelist())
            return path # ZIP members verified below.

        with patch.multiple(transport, command=command_mock, download=download_mock,
                            sensitive_policy=Mock(return_value=True)):
            result, status, _, _ = transport.archive(client, device, "6.49", self.root, preserve)
        self.assertIsNone(saved["crc"])
        self.assertEqual(device["display_name"], "CCR-BORDA-01")
        self.assertTrue(device["archive_name"].startswith("CCR-BORDA-01-"))
        self.assertTrue(device["archive_name"].endswith(".zip"))
        self.assertEqual(Path(result.name).suffix, ".zip")
        self.assertGreater(len(commands), 0) # Original export commands still ran.
        self.assertEqual(status, "credenciais_nao_verificadas")
        self.assertEqual(len(saved["names"]), 2) # RSC and native backup both retained.
        self.assertTrue(all(name.startswith("CCR-BORDA-01-") for name in saved["names"]))
        self.assertTrue(any(name.endswith(".backup") for name in saved["names"]))
        self.assertTrue(any(name.endswith(".rsc") for name in saved["names"]))
        self.assertTrue(Path(result).name.startswith("mka-")) # archive function returns a private staging name; service persists the friendly target.
        self.assertEqual(device["display_name"], "CCR-BORDA-01")
        self.assertTrue(device["archive_name"].endswith(".zip"))
        self.assertGreater(commands.index(":put [/system identity get name]"), commands.index(next(command for command in commands if command.startswith("/system backup save name=")))) # identity follows backup export.
        self.assertGreater(commands.index(":put [/system identity get name]"), commands.index(next(command for command in commands if command.startswith("/system backup save name=")))) # identity follows artifact fetch.

    def test_age_zip_is_decrypted_only_for_telegram_upload(self):
        generator = shutil.which("age-keygen")
        age_bin = shutil.which("age")
        if not generator or not age_bin:
            self.skipTest("age e age-keygen são necessários")
        identity = self.root / "identity"
        subprocess.run([generator, "-o", str(identity)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        recipient = subprocess.check_output([generator, "-y", str(identity)]).decode().strip()
        encrypted = self.root / "ROUTEROS-TESTE.zip.age"
        plain = self.file("payload.zip", b"zip payload")
        transport.age(plain, encrypted, "-r", recipient)
        plain.unlink()
        with patch.dict(os.environ, {"MKA_REDE_AGE": age_bin, "MKA_REDE_AGE_IDENTITY": str(identity)}), patch.object(telegram, "api") as send:
            telegram.send_path("12345:synthetic", "-42", "teste", encrypted, "ROUTEROS-TESTE.zip")
        self.assertEqual(send.call_args.args[2]["filename"], "ROUTEROS-TESTE.zip")
        self.assertEqual(send.call_args.args[3].read_bytes(), b"zip payload")
        self.assertTrue(encrypted.is_file())

    def test_age_round_trip_and_authentication(self):
        generator = shutil.which("age-keygen")
        if not generator or not shutil.which("age"):
            self.skipTest("age e age-keygen são necessários")
        identity = self.root / "identity"
        subprocess.run([generator, "-o", str(identity)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        public = subprocess.check_output([generator, "-y", str(identity)])
        recipients = self.file("recipients", public)
        source = self.file("sample.txt", "backup sintético")
        encrypted, restored = self.root / "sample.age", self.root / "restored.txt"
        transport.age(source, encrypted, "-R", recipients)
        transport.age(encrypted, restored, "-i", identity)
        self.assertEqual(source.read_bytes(), restored.read_bytes())
        encrypted.write_bytes(encrypted.read_bytes()[:-7])
        with self.assertRaises(transport.BackupError):
            transport.age(encrypted, self.root / "invalid.txt", "-i", identity)


class InstallerTests(Workspace):
    def test_provedor_places_link_after_backup_telegram_on_install_and_upgrade(self):
        telegram = (
            "// BACKUP TELEGRAM INICIO\r\n"
            'add_menu.provedor(JSON.stringify({plink: window.location.origin + "/admin/addons/backup_telegram/", ptext: "&#128190; Backup Telegram"}));\r\n'
            "// BACKUP TELEGRAM FIM\r\n"
        )
        other_addon = "// Outro addon\r\n"
        previous = installer.MENU_BLOCK.replace("&#128190; ", "").replace("\n", "\r\n") + "\r\n"
        expected = telegram + installer.MENU_BLOCK.replace("\n", "\r\n") + "\r\n" + other_addon
        self.assertEqual(installer.plan_menu(telegram + other_addon), expected)
        self.assertEqual(installer.plan_menu(telegram + other_addon + previous), expected)
        self.assertEqual(installer.plan_menu(expected), expected)

    def test_menu_is_idempotent_and_rejects_broken_markers(self):
        initial = "// Backup Telegram fica aqui\n"
        menu = installer.plan_menu(initial)
        self.assertTrue(menu.startswith(initial))
        self.assertEqual(menu, installer.plan_menu(menu))
        with self.assertRaises(ValueError):
            installer.plan_menu(initial + installer.BEGIN)

    def test_validation_error_restores_existing_and_removes_new(self):
        installed = self.file("existing", "old version")
        new = self.root / "new"
        real_atomic = installer.atomic

        def atomic(path, content, mode, uid=None, gid=None):
            if os.name == "nt":
                path.write_bytes(content)
            else:
                real_atomic(path, content, mode)

        with patch.multiple(installer, SNAPSHOTS=self.root, atomic=atomic):
            with self.assertRaisesRegex(RuntimeError, "validation"):
                installer.apply([(installed, b"new version", 0o644), (new, b"new", 0o644)],
                                Mock(side_effect=RuntimeError("validation")))
        self.assertEqual(installed.read_text(), "old version")
        self.assertFalse(new.exists())
        self.assertEqual(next(self.root.glob("install-*/state")).read_text().strip(), "restored")


if __name__ == "__main__":
    unittest.main()
