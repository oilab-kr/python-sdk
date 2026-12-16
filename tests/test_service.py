"""Service manager contracts. No real registration or OILAB server is needed."""

import json
import logging
import os
import signal
import stat
import subprocess
import sys
from argparse import Namespace
from pathlib import Path, PurePosixPath
from types import SimpleNamespace

import httpx
import pytest

from oilab import Worker, _daemon, _service, _windows, cli
from oilab._api import WorkerApi
from oilab._child import Context, run_command

SENTINEL = "axk_fixture_" + "synthetic-test-only"
URL = "https://api.test"
AUTHORIZED = {"worker": {"id": "w"}, "models": [{"id": "m", "concurrency": 1}]}


@pytest.fixture
def settings(monkeypatch, tmp_path):
    path = tmp_path / "service key.json"
    path.write_text(json.dumps({
        "keyId": "fixture", "secret": SENTINEL, "apiUrl": URL, "serviceName": "test",
        "organizationId": None, "createdAt": "2026-12-14T00:00:00Z",
    }), encoding="utf-8")
    if os.name == "nt":
        _windows.protect(path)
    else:
        path.chmod(0o600)
    monkeypatch.setenv("OILAB_SERVICE_KEY_FILE", str(path))
    return path


def respond(monkeypatch, status, body):
    seen = []

    def handle(request):
        seen.append((request.method, str(request.url), request.headers["authorization"]))
        return httpx.Response(status, json=body)

    def client(url, key, **kwargs):
        return WorkerApi(url, key, **kwargs, retries=0, transport=httpx.MockTransport(handle))

    monkeypatch.setattr(_service, "WorkerApi", client)
    return seen


def test_install_requires_a_path_and_refuses_conflicting_sources(settings, monkeypatch, capsys):
    seen = respond(monkeypatch, 200, AUTHORIZED)
    monkeypatch.setenv("OILAB_SERVICE_KEY", SENTINEL)
    assert cli.main(["service", "install"]) == 1
    assert "SERVICE_KEY_CONFLICT" in capsys.readouterr().err
    assert not {"OILAB_SERVICE_KEY", "OILAB_SERVICE_KEY_FILE", "OILAB_WORKER_KEY"}.intersection(os.environ)
    monkeypatch.setenv("OILAB_SERVICE_KEY", SENTINEL)
    assert cli.main(["service", "install"]) == 1
    assert "SERVICE_KEY_MISSING" in capsys.readouterr().err
    assert not seen


def test_install_rejects_an_api_mismatch_before_authentication(settings, monkeypatch, capsys):
    seen = respond(monkeypatch, 200, AUTHORIZED)
    monkeypatch.setenv("OILAB_API_URL", "https://other.test")
    assert cli.main(["service", "install", "--key-file", str(settings)]) == 1
    assert "SERVICE_KEY_API_MISMATCH" in capsys.readouterr().err
    assert not seen


def test_replacing_the_file_is_checked_on_each_start(settings, monkeypatch, capsys):
    seen = respond(monkeypatch, 200, AUTHORIZED)
    original = json.loads(settings.read_text())
    with _service.open_api(settings)._client as client:
        assert client.headers["authorization"] == "Bearer " + SENTINEL
    settings.write_text(json.dumps({**original, "secret": SENTINEL + "\nother"}))
    assert cli.main(["service", "install"]) == 1
    assert not seen
    rotated = SENTINEL + "-rotated"
    settings.write_text(json.dumps({**original, "secret": rotated}))
    with _service.open_api(settings)._client as client:
        assert client.headers["authorization"] == "Bearer " + rotated
    assert SENTINEL not in str(capsys.readouterr())


@pytest.mark.parametrize(("status", "body", "expected"), [
    (401, {"code": SENTINEL}, "401 키 인증 실패"),
    (403, {"code": SENTINEL}, "403 접근 거부"),
    (404, {"code": SENTINEL}, "404 서버에 /v1/research-model-workers/me 없음"),
    (200, {**AUTHORIZED, "worker": {"id": ""}}, "워커 노드 정보 없음"),
    (200, {**AUTHORIZED, "worker": {}}, "워커 노드 정보 없음"),
    (200, {"models": []}, "워커 노드 정보 없음"),
    (200, {**AUTHORIZED, "models": []}, "받을 모델 없음"),
])
def test_rejection_precedes_any_registration(settings, monkeypatch, status, body, expected, capsys, caplog):
    seen = respond(monkeypatch, status, body)
    monkeypatch.setattr(_service, "_linux", lambda *_: pytest.fail("registered"))
    monkeypatch.setattr(_windows, "manage", lambda *_: pytest.fail("registered"))
    assert cli.main(["service", "install"]) == 1
    assert seen == [("GET", URL + "/v1/research-model-workers/me", "Bearer " + SENTINEL)]
    captured = capsys.readouterr()
    assert expected in captured.err
    assert SENTINEL not in captured.out + captured.err + caplog.text


def test_install_accepts_authorized_models_without_importing_the_app(settings, monkeypatch):
    respond(monkeypatch, 200, AUTHORIZED)
    calls = []
    monkeypatch.setattr(_service, "_linux", lambda args, path: calls.append(args.app))
    monkeypatch.setattr(_windows, "manage", lambda args, path: calls.append(args.app))
    assert cli.main(["service", "install", "uninstalled:worker"]) == 0
    assert calls == ["uninstalled:worker"]


def test_service_checks_again_after_key_rotation(settings, monkeypatch, caplog):
    seen = respond(monkeypatch, 200, {**AUTHORIZED, "models": []})
    assert _daemon.Daemon().run("uninstalled:worker", settings) == 78
    assert len(seen) == 1
    assert "받을 모델 없음" in caplog.text and SENTINEL not in caplog.text


def test_missing_app_is_a_configuration_failure(settings, monkeypatch, caplog):
    respond(monkeypatch, 200, AUTHORIZED)
    assert _daemon.Daemon().run("missing_model_module:worker", settings) == 78
    assert "missing_model_module:worker" in caplog.text and SENTINEL not in caplog.text


def test_systemd_uses_the_current_python_and_graceful_stop(monkeypatch):
    monkeypatch.setattr(sys, "executable", "/srv/Model Runner/25%/bin/python")
    for account, target in [(None, "default.target"), ("model", "multi-user.target")]:
        unit = _service.systemd_unit("app:worker", PurePosixPath("/srv/model"), PurePosixPath("/etc/oilab-worker/service-key.json"), account)
        assert 'ExecStart=:"/srv/Model Runner/25%%/bin/python" -I -m oilab._daemon app:worker' in unit
        assert f"WantedBy={target}" in unit
        assert ("User=model\n" in unit) is bool(account)
        assert "KillMode=mixed\n" in unit and "TimeoutStopSec=infinity\n" in unit
        assert "Restart=on-failure\n" in unit and "RestartPreventExitStatus=78\n" in unit
        assert "LoadCredential=service-key.json:" in unit and "StandardError=journal" in unit
        assert SENTINEL not in unit and "Environment=" not in unit
    for bad in ("root", "0", "model\nUser=root"):
        with pytest.raises(_service.WorkerConfigError):
            _service.systemd_unit("app", Path.cwd(), Path("key"), bad)


@pytest.mark.parametrize(("name", "valid"), [
    ("model\u3000test", True), ("model\u00a0test", True), ("model\u2028test", True),
    ("model\u0007test", False), ("model\u200btest", False), ("model\ue000test", False),
    ("\u3000", False), ("가" * 80, True), ("가" * 81, False), ("𐐀" * 41, False),
])
def test_service_name_matches_the_key_file_schema(settings, monkeypatch, name, valid):
    data = json.loads(settings.read_text())
    settings.write_text(json.dumps({**data, "serviceName": name}))
    seen = respond(monkeypatch, 200, AUTHORIZED)
    if valid:
        api = _service.open_api(settings)
        try:
            assert api.whoami() == AUTHORIZED
        finally:
            api.close()
        assert len(seen) == 1
    else:
        with pytest.raises(_service.KeyConfigError) as error:
            _service.open_api(settings)
        assert error.value.code == "SERVICE_KEY_FILE_INVALID"
        assert not seen


def test_daemon_removes_credentials_before_and_after_import(settings, monkeypatch):
    names = ("OILAB_SERVICE_KEY", "OILAB_SERVICE_KEY_FILE", "OILAB_WORKER_KEY")
    observed = []

    def capture(*args):
        observed.append(set(names).intersection(os.environ))

    def load(app):
        capture()
        for name in names:
            monkeypatch.setenv(name, "unused")
        return SimpleNamespace(_run=capture)

    for name in names:
        monkeypatch.setenv(name, "unused")
    monkeypatch.setattr(_daemon, "_load", load)
    respond(monkeypatch, 200, AUTHORIZED)
    assert _daemon.Daemon().run("app:worker", settings) == 0
    assert observed == [set(), set()]


if sys.platform == "linux":
    def simulate_owner(monkeypatch, file, uid):
        # Keep the real open, mode and file type. Only ownership needs privilege to change.
        original = os.fstat
        target = file.stat()

        def fstat(fd):
            info = original(fd)
            if not os.path.samestat(target, info):
                return info
            fields = list(info)
            fields[stat.ST_UID] = uid
            return os.stat_result(fields)

        monkeypatch.setattr(os, "fstat", fstat)
        monkeypatch.setattr(os, "geteuid", lambda: 1001)

    @pytest.mark.parametrize(("owner", "mode", "accepted"), [
        (0, 0o440, True), (0, 0o400, True), (1001, 0o400, True),
        (0, 0o644, False), (0, 0o460, False), (0, 0o442, False),
        (1002, 0o440, False), (1002, 0o400, False), (1001, 0o440, False),
    ])
    def test_systemd_credential_ownership_and_acl(settings, monkeypatch, owner, mode, accepted):
        key = settings.rename(settings.parent / "service-key.json")
        key.chmod(mode)
        simulate_owner(monkeypatch, key, owner)
        monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(key.parent))
        monkeypatch.setattr(sys, "argv", ["oilab._daemon", "app:worker"])
        monkeypatch.setattr(signal, "signal", lambda *_: None)
        started = []
        monkeypatch.setattr(_daemon, "_load", lambda app: SimpleNamespace(_run=lambda api, models: started.append(app)))
        seen = respond(monkeypatch, 200, AUTHORIZED)
        assert _daemon.main() == (0 if accepted else 78)
        assert len(seen) == int(accepted)
        assert started == (["app:worker"] if accepted else [])
        assert "CREDENTIALS_DIRECTORY" not in os.environ

    @pytest.mark.parametrize(("owner", "mode"), [
        (0, 0o440), (0, 0o640), (1002, 0o600), (1002, 0o400), (1001, 0o644),
    ])
    def test_ordinary_files_never_get_the_systemd_exception(settings, monkeypatch, owner, mode):
        settings.chmod(mode)
        simulate_owner(monkeypatch, settings, owner)
        monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(settings.parent / "credentials"))
        with pytest.raises(_service.KeyConfigError) as error:
            Worker(api_url=URL)._api()
        assert error.value.code == "SERVICE_KEY_FILE_INVALID"

    @pytest.mark.parametrize("directory", [None, "", "relative"])
    def test_missing_systemd_credentials_are_a_permanent_configuration_error(monkeypatch, directory, caplog):
        if directory is not None:
            monkeypatch.setenv("CREDENTIALS_DIRECTORY", directory)
        monkeypatch.setattr(signal, "signal", lambda *_: None)
        assert _daemon.main() == 78
        assert "LoadCredential" in caplog.text

    @pytest.mark.parametrize("uid", [None, 0, 1100])
    def test_system_install_checks_the_account_before_writing_any_unit(settings, monkeypatch, uid):
        import pwd

        def lookup(name):
            assert name == "model"
            if uid is None:
                raise KeyError(name)
            return SimpleNamespace(pw_uid=uid)

        monkeypatch.setattr(pwd, "getpwnam", lookup)
        calls = []
        monkeypatch.setattr(_service, "_linux", lambda args, path: calls.append(args.run_as))
        respond(monkeypatch, 200, AUTHORIZED)
        result = cli.main(["service", "install", "--system", "--run-as", "model"])
        assert result == (0 if uid == 1100 else 1)
        assert calls == (["model"] if uid == 1100 else [])

    def test_user_install_status_logs_and_uninstall(settings, monkeypatch, tmp_path, capsys):
        respond(monkeypatch, 200, AUTHORIZED)
        calls = []

        def invoke(argv, **kwargs):
            calls.append(argv)
            return subprocess.CompletedProcess(argv, 0, stdout=f"active {SENTINEL}\n".encode())

        monkeypatch.setattr(subprocess, "run", invoke)
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
        unit = tmp_path / "systemd/user/oilab-worker.service"
        monkeypatch.delenv("OILAB_SERVICE_KEY_FILE")
        assert cli.main(["service", "install", "--key-file", str(settings)]) == 0
        assert f"LoadCredential=service-key.json:{settings}" in unit.read_text()
        assert SENTINEL not in unit.read_text()
        assert calls[1] == ("systemctl", "--user", "enable", "--now", unit.name)
        for action in ("status", "logs"):
            assert cli.main(["service", action]) == 0
            output = capsys.readouterr()
            assert "active" in output.out and SENTINEL not in output.out + output.err
        assert "show" in calls[2] and "--user-unit" in calls[3]
        assert cli.main(["service", "uninstall"]) == 0
        assert calls[-2] == ("systemctl", "--user", "disable", "--now", unit.name)
        assert SENTINEL not in repr(calls) and not unit.exists() and settings.exists()

    @pytest.mark.parametrize("mode", [0o640, 0o644])
    def test_readable_or_linked_key_is_refused_before_network_access(settings, monkeypatch, mode):
        seen = respond(monkeypatch, 200, AUTHORIZED)
        settings.chmod(mode)
        with pytest.raises(_service.KeyConfigError) as error:
            Worker(api_url=URL)._api()
        assert error.value.code == "SERVICE_KEY_FILE_INVALID"
        monkeypatch.setenv("OILAB_SERVICE_KEY_FILE", str(settings))
        assert cli.main(["service", "install"]) == 1
        settings.chmod(0o600)
        target = settings.rename(settings.with_suffix(".old"))
        settings.symlink_to(target)
        monkeypatch.setenv("OILAB_SERVICE_KEY_FILE", str(settings))
        assert cli.main(["service", "install"]) == 1
        assert not seen


def test_windows_definition_uses_service_account_and_quoted_paths(monkeypatch):
    monkeypatch.setattr(sys, "_base_executable", r"C:\Program Files\Python\python.exe")
    monkeypatch.setattr(sys, "executable", r"C:\model\.venv\Scripts\python.exe")
    monkeypatch.setattr(sys, "prefix", r"C:\model\.venv")
    monkeypatch.setattr(_windows.sysconfig, "get_path", lambda name: r"C:\model\.venv\Lib\site-packages")
    create, sidtype, failure, start = _windows.install_commands("sc.exe", "app:worker", Path("model folder"), Path("key file.json"))
    assert create[:4] == ["sc.exe", "create", "OILABWorker", "binPath="]
    assert create[4].startswith(r'"C:\Program Files\Python\python.exe" -I -S -c ')
    assert create[4].endswith(r'C:\model\.venv\Lib\site-packages app:worker "model folder" "key file.json"')
    assert create[5:9] == ["start=", "auto", "obj=", r"NT SERVICE\OILABWorker"]
    assert sidtype == ["sc.exe", "sidtype", "OILABWorker", "unrestricted"]
    assert _windows.install_commands("sc.exe", "app:worker", Path("model folder"), Path("key file.json"), start=False) == [
        create, sidtype, failure,
    ]
    assert failure[-1] == "restart/10000/restart/30000/restart/60000"
    assert start == ["sc.exe", "start", "OILABWorker"]
    assert SENTINEL not in repr((create, sidtype, failure, start))
    sid = "S-1-5-80-531872659-1963583997-233212011-697671802-1388957872"
    assert _windows.KEY_ACL == f"D:P(A;;FA;;;BA)(A;;FR;;;{sid})"
    assert sid in _windows.ROOT_ACL and sid in _windows.LOG_ACL


def test_base_interpreter_loads_the_venv_before_starting_the_service(tmp_path):
    # Run the exact bootstrap without a system site or an inherited PYTHONPATH.
    package = tmp_path / "packages with spaces" / "oilab"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "_daemon.py").write_text(
        "import sys\n"
        "def main():\n"
        "    assert sys.argv[1:] == ['app:worker', 'model folder', 'key file.json']\n"
        "    assert sys.prefix == 'venv' and sys.executable == 'venv-python'\n"
        "    print('ready')\n"
    )
    result = subprocess.run(
        [sys._base_executable, "-I", "-S", "-c", _windows._BOOTSTRAP, "venv", "venv-python",
         str(package.parent), "app:worker", "model folder", "key file.json"],
        check=True, capture_output=True, text=True,
    )
    assert result.stdout.strip() == "ready"


@pytest.mark.parametrize("defer", [True, False])
def test_windows_install_defers_start_only_when_requested(settings, monkeypatch, defer):
    respond(monkeypatch, 200, AUTHORIZED)
    monkeypatch.setattr(_service, "WINDOWS", True)
    monkeypatch.setattr(_windows, "require_extra", lambda: None)
    monkeypatch.setattr(_windows, "verify", lambda path: None)
    monkeypatch.setattr(_windows, "_directory", lambda: settings.parent)
    monkeypatch.setattr(_windows, "secure_directory", lambda path: None)
    monkeypatch.setitem(sys.modules, "win32service", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "win32serviceutil", SimpleNamespace())
    monkeypatch.setenv("SystemRoot", "Windows")
    calls = []
    def record(sc, action, *args):
        calls.append(action)
        assert SENTINEL not in repr(args)
        if action == "create":
            assert str(settings) in args[2]

    monkeypatch.setattr(_windows, "command", record)
    options = ["--no-start"] if defer else []
    assert cli.main(["service", "install", "app:worker", *options]) == 0
    assert calls == ["create", "sidtype", "failure"] + ([] if defer else ["start"])


@pytest.fixture
def service_class(monkeypatch):
    services = []
    class Framework:
        def __init__(self, args):
            self.states = []

        def ReportServiceStatus(self, state, waitHint):
            self.states.append((state, waitHint))

    monkeypatch.setitem(sys.modules, "win32service", SimpleNamespace(SERVICE_STOP_PENDING=3))
    monkeypatch.setitem(sys.modules, "win32serviceutil", SimpleNamespace(ServiceFramework=Framework))
    monkeypatch.setitem(sys.modules, "servicemanager", SimpleNamespace(
        Initialize=lambda: None, PrepareToHostSingle=services.append, StartServiceCtrlDispatcher=lambda: None,
    ))
    _windows.dispatch("app:worker", Path.cwd(), Path("key file.json"))
    return services[0]


def test_windows_stop_and_shutdown_signal_the_daemon(service_class):
    for control in ("SvcStop", "SvcShutdown"):
        service = service_class(["OILABWorker"])
        service.daemon.worker = Worker()
        try:
            getattr(service, control)()
            assert service.daemon.worker._stop.is_set()
        finally:
            service.done.set()
        assert service.states == [(3, 30000)]


@pytest.mark.parametrize("code", [0, 1, 78])
def test_windows_recovery_only_on_unexpected_failure(monkeypatch, service_class, tmp_path, code):
    service = service_class(["OILABWorker"])
    exits = []
    monkeypatch.setattr(_windows, "_directory", lambda: tmp_path)
    monkeypatch.setattr(_windows, "RotatingFileHandler", lambda *a, **kw: logging.NullHandler())
    monkeypatch.setattr(logging, "shutdown", lambda: None)
    monkeypatch.setattr(os, "_exit", exits.append)
    monkeypatch.setattr(service.daemon, "run", lambda app, key: code)
    if code == 78:
        with pytest.raises(RuntimeError, match="configuration error"):
            service.SvcDoRun()
    else:
        service.SvcDoRun()
    assert exits == ([1] if code == 1 else [])
    assert service.done.is_set()


@pytest.mark.parametrize("status", [401, 403])
@pytest.mark.parametrize("stage", ["lease", "extend"])
def test_runtime_key_refusal_prevents_service_restart(settings, monkeypatch, stage, status, caplog):
    calls = []

    def handle(request):
        action = request.url.path.split("/")[-1]
        calls.append(action)
        if action == "me":
            return httpx.Response(200, json=AUTHORIZED)
        if action == "report":
            return httpx.Response(200, json={})
        if action == "lease" and stage == "extend" and calls.count("lease") == 1:
            return httpx.Response(200, json={"attempt": {
                "id": "a", "attemptNo": 1, "runId": "run", "leaseSeconds": 3,
                "leaseExpiresAt": "2099-01-01T00:00:00Z", "leaseToken": "example",
            }})
        return httpx.Response(status, json={"code": SENTINEL})

    worker = Worker(model_files=["model"], base_dir=settings.parent)
    (settings.parent / "model").write_bytes(b"weight")
    worker.handler()(lambda inputs, ctx: {})
    monkeypatch.setattr(_daemon, "_load", lambda app: worker)
    monkeypatch.setattr(_service, "WorkerApi", lambda url, key, **kw: WorkerApi(
        url, key, transport=httpx.MockTransport(handle), retries=0,
    ))
    monkeypatch.setattr(worker, "_run_attempt", lambda api, slot, attempt, work, lost: lost.wait(5))
    assert _daemon.Daemon().run("app:worker", settings) == 78
    assert calls == (["me", "report", "lease", "extend"] if stage == "extend" else ["me", "report", "lease"])
    assert str(status) in caplog.text and SENTINEL not in caplog.text


if sys.platform == "win32":
    def test_windows_rejects_an_extra_read_grant(settings, monkeypatch):
        seen = respond(monkeypatch, 200, AUTHORIZED)
        _windows._protect(settings, _windows.KEY_ACL + "(A;;FR;;;BU)")
        assert cli.main(["service", "install"]) == 1
        assert not seen


def test_windows_status_logs_and_stop_before_delete(monkeypatch, tmp_path, capsys):
    calls = []
    monkeypatch.setenv("SystemRoot", "Windows")
    monkeypatch.setitem(sys.modules, "win32service", SimpleNamespace(SERVICE_STOP_PENDING=3, SERVICE_STOPPED=1))
    monkeypatch.setitem(sys.modules, "win32serviceutil", SimpleNamespace(
        QueryServiceStatus=lambda name: (None, 4),
        WaitForServiceStatus=lambda name, state, timeout: calls.append(("wait", state)),
    ))

    def invoke(argv, **kwargs):
        calls.append(argv[1:])
        return subprocess.CompletedProcess(argv, 0, stdout=f"running {SENTINEL}".encode())

    monkeypatch.setattr(subprocess, "run", invoke)
    monkeypatch.setattr(_windows, "_directory", lambda: tmp_path)
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs/worker.log").write_text(f"active {SENTINEL}", encoding="utf-8")
    for action, text in [("status", "running"), ("logs", "active")]:
        _windows.manage(Namespace(action=action), tmp_path)
        output = capsys.readouterr()
        assert text in output.out and SENTINEL not in output.out + output.err
    _windows.manage(Namespace(action="uninstall"), tmp_path)
    assert calls == [("query", "OILABWorker"), ("stop", "OILABWorker"), ("wait", 1), ("delete", "OILABWorker")]


def test_stop_drains_the_accepted_run_and_never_leases_another(settings, monkeypatch, caplog):
    daemon = _daemon.Daemon()
    worker = Worker(model_files=["model"], base_dir=settings.parent)
    (settings.parent / "model").write_bytes(b"weight")
    worker.handler()(lambda inputs, ctx: {})
    monkeypatch.setattr(_daemon, "_load", lambda app: worker)
    respond(monkeypatch, 200, AUTHORIZED)
    events = []

    def lease(*args):
        events.append("lease")
        assert events == ["lease"]
        return {"id": "accepted"}

    def process(api, slot, attempt):
        events.append(attempt["id"])
        daemon.stop(signal.SIGTERM, None)
        assert worker._stop.is_set()
        events.append("reported")

    monkeypatch.setattr(WorkerApi, "lease", lease)
    monkeypatch.setattr(worker, "_process", process)
    caplog.set_level(logging.INFO)
    assert daemon.run("app:worker", settings) == 0
    assert events == ["lease", "accepted", "reported"]
    assert SENTINEL not in caplog.text and "워커 노드 종료" in caplog.text


def test_formatter_masks_a_key_in_a_log_argument():
    record = logging.LogRecord("worker", logging.WARNING, "", 0, "error %s", (SENTINEL,), None)
    assert _daemon.Formatter().format(record) == "error [키 생략]"


@pytest.mark.parametrize("source", ["value", "file", "both"])
def test_cli_checks_credentials_before_sending_a_request(settings, monkeypatch, source, capsys):
    if source == "value":
        monkeypatch.delenv("OILAB_SERVICE_KEY_FILE")
    if source != "file":
        monkeypatch.setenv("OILAB_SERVICE_KEY", SENTINEL)
    monkeypatch.setenv("OILAB_API_URL", URL)
    monkeypatch.setattr(cli, "_load", lambda app: Worker())
    seen = respond(monkeypatch, 401, {"code": "UNAUTHENTICATED"})
    monkeypatch.setattr("oilab.worker.WorkerApi", _service.WorkerApi)
    assert cli.main(["test"]) == 1
    output = capsys.readouterr()
    if source == "both":
        assert not seen and "SERVICE_KEY_CONFLICT" in output.err
    else:
        assert seen == [("GET", URL + "/v1/research-model-workers/me", "Bearer " + SENTINEL)]
        assert "키 인증 실패" in output.err
    assert SENTINEL not in output.out + output.err


def test_external_command_cannot_inherit_credentials(monkeypatch, tmp_path):
    for name in ("OILAB_SERVICE_KEY_FILE", "OILAB_SERVICE_KEY", "OILAB_WORKER_KEY"):
        monkeypatch.setenv(name, SENTINEL)
    ctx = Context({"runId": "r", "attemptNo": 1, "purpose": "try", "modelId": "m", "outputDir": str(tmp_path / "out")}, None,
                  SimpleNamespace(is_set=lambda: False))
    script = ("import json, os; json.dump({'keys': [k for k in ('OILAB_SERVICE_KEY','OILAB_SERVICE_KEY_FILE','OILAB_WORKER_KEY') if k in os.environ]}, "
              "open(os.environ['OILAB_OUTPUT_JSON'], 'w'))")
    assert run_command([sys.executable, "-c", script], {}, ctx, str(tmp_path)) == {"keys": []}
