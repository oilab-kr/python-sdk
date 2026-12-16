"""Explicit Windows CI tests. The hosted runner owns the disposable runtime and service."""

import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import win32api
import win32con
import win32event
import win32security
import win32service
import win32serviceutil

from oilab import _windows
from oilab._child import Registry
from oilab.worker import _Slot

NAME = "OILABWorker"
SC = str(Path(os.environ["SystemRoot"]) / "System32/sc.exe")
KEY = "axk_fixture_" + "local-scm-test"
APP = """import logging
import os
from oilab import Worker

logging.info("service-pid=%s", os.getpid())
worker = Worker(model_files=["app.py"])

@worker.handler()
def predict(inputs, ctx):
    return {"value": inputs["value"] + 1}
"""


def sc(action, *, check=True):
    return subprocess.run([SC, action, NAME], check=check, capture_output=True, text=True, encoding="oem")


def test_real_scm_worker(monkeypatch, tmp_path):
    root = Path(sys.prefix).parent
    assert root == Path(os.environ["RUNNER_TEMP"]) / "oilab-scm-runtime"
    assert Path(sys._base_executable).is_relative_to(root)
    assert sys.executable != sys._base_executable
    assert sc("query", check=False).returncode == 1060  # ERROR_SERVICE_DOES_NOT_EXIST
    folder = Path(os.environ["ProgramData"]) / NAME
    assert not folder.exists()
    app = root / "sample model"
    app.mkdir()
    (app / "app.py").write_text(APP, encoding="utf-8")
    completed = threading.Event()
    offered = threading.Event()

    class Relay(BaseHTTPRequestHandler):
        def answer(self, status, data=None):
            self.send_response(status)
            self.end_headers()
            if data is not None:
                self.wfile.write(json.dumps(data).encode())

        def do_GET(self):
            if self.path != "/v1/research-model-workers/me" or self.headers.get("Authorization") != "Bearer " + KEY:
                return self.answer(403)
            self.answer(200, {"worker": {"id": "w"}, "models": [{"id": "m", "concurrency": 1}]})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.headers.get("Authorization") != "Bearer " + KEY:
                return self.answer(401)
            if self.path == "/v1/research-model-workers/me/models/m/report":
                return self.answer(200, {"workerId": "w", "report": body})
            if self.path == "/v1/research-model-runs/lease":
                if offered.is_set():
                    time.sleep(0.25)
                    return self.answer(204)
                offered.set()
                return self.answer(200, {"attempt": {
                    "id": "attempt", "modelId": "m", "runId": "run", "attemptNo": 1, "purpose": "try",
                    "input": {"value": 4}, "inputSha256": hashlib.sha256(b'{"value":4}').hexdigest(),
                    "modelFingerprint": "0" * 64, "leaseToken": "local", "leaseSeconds": 60,
                    "leaseExpiresAt": "2099-01-01T00:00:00Z", "runDeadlineAt": "2099-01-01T00:00:00Z",
                }})
            if self.path == "/v1/research-model-attempts/attempt/complete" and body.get("output") == {"value": 5}:
                completed.set()
                return self.answer(200, {})
            self.answer(400)

    def cli(action, *options):
        return subprocess.run(
            [sys.executable, "-I", "-m", "oilab.cli", "service", action, *options],
            cwd=app, text=True, check=True, timeout=60,
        )

    with ThreadingHTTPServer(("127.0.0.1", 0), Relay) as server:
        monkeypatch.setenv("OILAB_API_URL", f"http://127.0.0.1:{server.server_port}")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            key = tmp_path / "service-key.json"
            key.write_text(json.dumps({
                "keyId": "fixture", "secret": KEY, "apiUrl": os.environ["OILAB_API_URL"], "serviceName": "test",
                "organizationId": None, "createdAt": "2026-12-14T00:00:00Z",
            }))
            cli("protect", "--key-file", str(key))
            cli("install", "--key-file", str(key), "--no-start")
            assert KEY not in sc("qc").stdout and str(key) in sc("qc").stdout
            assert "STOPPED" in sc("query").stdout
            assert _windows.SERVICE_SID in sc("showsid").stdout
            # showsid can compute a SID even before the account exists. Check the actual account mapping.
            sid, _, _ = win32security.LookupAccountName(None, _windows.ACCOUNT)
            assert win32security.ConvertSidToStringSid(sid) == _windows.SERVICE_SID
            subprocess.run(
                ["icacls.exe", str(root), "/grant", f"{_windows.ACCOUNT}:(OI)(CI)RX", "/T", "/Q"], check=True
            )
            sc("start")
            win32serviceutil.WaitForServiceStatus(NAME, win32service.SERVICE_RUNNING, 30)
            assert "RUNNING" in sc("query").stdout
            pid = re.search(r"PID\s*:\s*(\d+)", sc("queryex").stdout).group(1)
            assert completed.wait(45), "the service did not finish the mock run"
            logs = (folder / _windows.LOG).read_text(encoding="utf-8")
            assert f"service-pid={pid}\n" in logs and KEY not in logs
            sc("stop")
            win32serviceutil.WaitForServiceStatus(NAME, win32service.SERVICE_STOPPED, 30)
            assert "STOPPED" in sc("query").stdout
            assert win32serviceutil.QueryServiceStatus(NAME)[3] == 0
            cli("uninstall")  # sc delete
            assert sc("query", check=False).returncode == 1060
        finally:
            if sc("query", check=False).returncode == 0:
                sc("stop", check=False)
                sc("delete", check=False)
            server.shutdown()
            if (folder / _windows.LOG).exists():
                print(_windows.redact((folder / _windows.LOG).read_text(encoding="utf-8")))
            key.unlink(missing_ok=True)


def test_cancel_terminates_the_external_programs_child(tmp_path):
    # The direct program exits on terminate(). Its own child must not survive cancellation.
    with socket.create_server(("127.0.0.1", 0)) as listener:
        listener.settimeout(20)
        child = (
            "import os,socket,time;"
            f"s=socket.create_connection({listener.getsockname()!r});"
            "s.sendall(str(os.getpid()).encode());s.close();time.sleep(60)"
        )
        program = f"import subprocess,sys;subprocess.run([sys.executable,'-c',{child!r}])"
        registry = Registry(commands={None: [sys.executable, "-c", program]}, base_dir=str(tmp_path))
        slot = _Slot(registry)
        deadline = time.time() + 30
        job = {"inputs": {}, "modelId": "m", "runId": "r", "attemptNo": 1, "purpose": "try",
               "outputDir": str(tmp_path / "out"), "deadline": deadline}
        with ThreadPoolExecutor(max_workers=1) as pool:
            try:
                result = pool.submit(slot.execute, job, deadline)
                with listener.accept()[0] as conn:
                    pid = int(conn.makefile("rb").read())
                process = win32api.OpenProcess(win32con.SYNCHRONIZE, False, pid)
                try:
                    assert win32event.WaitForSingleObject(process, 0) == win32event.WAIT_TIMEOUT
                    slot.cancelled.set()
                    assert result.result(20)["kind"] in ("cancelled", "stopped")
                    assert win32event.WaitForSingleObject(process, 5000) == win32event.WAIT_OBJECT_0
                finally:
                    process.Close()
            finally:
                slot.cancelled.set()
                try:
                    result.result(20)
                finally:
                    slot.stop()
