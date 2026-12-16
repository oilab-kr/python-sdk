"""Explicit integration test for the disposable Ubuntu runner's system manager."""

import json
import os
import pwd
import subprocess
import sys
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

UNIT = "oilab-worker.service"
KEY = "axk_fixture_" + "local-systemd-test"
APP = """from oilab import Worker

worker = Worker(model_files=["app.py"])

@worker.handler()
def predict(inputs, ctx):
    return {}
"""


@contextmanager
def relay(directory):
    """Only the daemon leases work. Installation alone cannot satisfy the readiness check."""
    leasing = threading.Event()
    finished = threading.Event()

    class Relay(BaseHTTPRequestHandler):
        def reply(self, path, body=None):
            if self.path != path or self.headers.get("Authorization") != "Bearer " + KEY:
                self.send_error(403)
                return False
            self.send_response(204 if body is None else 200)
            self.end_headers()
            if body is not None:
                self.wfile.write(json.dumps(body).encode())
            return True

        def do_GET(self):
            self.reply("/v1/research-model-workers/me", {
                "worker": {"id": "w"}, "models": [{"id": "m", "concurrency": 1}],
            })

        def do_PUT(self):
            self.reply("/v1/research-model-workers/me/models/m/report", {})

        def do_POST(self):
            finished.wait(0.25)
            if self.reply("/v1/research-model-runs/lease"):
                leasing.set()

    (directory / "app.py").write_text(APP, encoding="utf-8")
    with ThreadingHTTPServer(("127.0.0.1", 0), Relay) as server:
        key = directory / "service-key.json"
        with key.open("x", encoding="utf-8") as stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump({
                "keyId": "fixture", "secret": KEY, "apiUrl": f"http://127.0.0.1:{server.server_port}",
                "serviceName": "test", "organizationId": None, "createdAt": "2026-12-14T00:00:00Z",
            }, stream)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield key, leasing
        finally:
            finished.set()
            server.shutdown()
            thread.join()


def test_real_system_service(tmp_path):
    assert os.environ.get("GITHUB_ACTIONS") == "true" and os.getuid() != 0
    account = pwd.getpwuid(os.getuid()).pw_name
    unit = Path("/etc/systemd/system") / UNIT

    def run(*args):
        return subprocess.run(args, cwd=tmp_path, check=True, capture_output=True, text=True, timeout=60).stdout

    def cli(action, *args):
        run("sudo", "-n", sys.executable, "-I", "-m", "oilab.cli", "service", action, "--system", *args)

    def prop(name):
        return run("systemctl", "show", UNIT, "--property", name, "--value").strip()

    assert prop("LoadState") == "not-found" and not unit.is_symlink()
    with relay(tmp_path) as (key, leasing):
        run("sudo", "-n", "chown", "root:root", str(key))
        assert key.stat().st_uid == 0 and key.stat().st_mode & 0o777 == 0o600
        try:
            cli("install", "--run-as", account, "--key-file", str(key))
            definition = unit.read_text()
            assert f"LoadCredential=service-key.json:{key}" in definition and KEY not in definition
            assert prop("User") == account
            assert leasing.wait(30), "daemon did not reach lease, ExecMainStatus=" + prop("ExecMainStatus")
            assert prop("ActiveState") == "active" and prop("SubState") == "running"
            assert prop("ExecMainStatus") == "0" and prop("NRestarts") == "0"
            run("sudo", "-n", "systemctl", "stop", UNIT)
            assert prop("Result") == "success" and prop("ExecMainStatus") == "0"
        finally:
            if unit.is_file() and f"LoadCredential=service-key.json:{key}" in unit.read_text():
                cli("uninstall")
        assert not unit.exists() and prop("LoadState") == "not-found"
