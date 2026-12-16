"""`oilab-worker` as a command: the guide promises a fixed last stderr line on exit code 1 and a per-model fingerprint.

Expected lines come from the troubleshooting guide (docs/troubleshooting.md, exit codes and the last-line table).
"""

import json
import sys
import textwrap

import httpx
import pytest

from oilab import cli
from oilab._api import WorkerApi

APP = """
from oilab import Worker

worker = Worker(model_files=["shared.json"])


@worker.handler()
def every(inputs, ctx):
    return {}


@worker.handler("model-2", model_files=["second.json"])
def second(inputs, ctx):
    return {}
"""


@pytest.fixture
def app(tmp_path, monkeypatch):
    (tmp_path / "app.py").write_text(textwrap.dedent(APP), encoding="utf-8")
    (tmp_path / "shared.json").write_text('{"w": 1}', encoding="utf-8")
    (tmp_path / "second.json").write_text('{"w": 2}', encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OILAB_IMAGE_DIGEST", raising=False)
    # Each test imports its own app.py.
    monkeypatch.delitem(sys.modules, "app", raising=False)
    return tmp_path


def last_line(text: str) -> str:
    return text.strip().splitlines()[-1]


def test_fingerprint_without_a_model_uses_the_worker_files(app, capsys):
    assert cli.main(["fingerprint", "app:worker"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert [row["name"] for row in out["weightFingerprints"]["files"]] == ["shared.json"]


def test_fingerprint_for_a_model_uses_that_model_files(app, capsys):
    assert cli.main(["fingerprint", "app:worker"]) == 0
    shared = json.loads(capsys.readouterr().out)
    assert cli.main(["fingerprint", "app:worker", "--model", "model-2"]) == 0
    second = json.loads(capsys.readouterr().out)
    assert [row["name"] for row in second["weightFingerprints"]["files"]] == ["second.json"]
    assert second["fingerprint"] != shared["fingerprint"]


def test_fingerprint_for_a_model_without_its_own_files_falls_back_to_the_worker_files(app, capsys):
    assert cli.main(["fingerprint", "app:worker", "--model", "model-9"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert [row["name"] for row in out["weightFingerprints"]["files"]] == ["shared.json"]


def test_a_missing_model_file_ends_with_a_settings_line(app, capsys):
    (app / "shared.json").unlink()
    assert cli.main(["fingerprint", "app:worker"]) == 1
    err = capsys.readouterr().err
    assert last_line(err) == "설정 오류: model file not found: shared.json"
    assert "Traceback" not in err


def test_a_malformed_image_digest_ends_with_a_settings_line(app, capsys, monkeypatch):
    monkeypatch.setenv("OILAB_IMAGE_DIGEST", "latest")
    assert cli.main(["fingerprint", "app:worker"]) == 1
    err = capsys.readouterr().err
    assert last_line(err).startswith("설정 오류: OILAB_IMAGE_DIGEST must look like sha256:")
    assert "Traceback" not in err


def serve(monkeypatch, respond) -> None:
    """Answer the CLI's API calls in memory, whatever proxy or firewall the machine has."""
    monkeypatch.setenv("OILAB_API_URL", "https://api.test")
    monkeypatch.setenv("OILAB_SERVICE_KEY", "k")
    monkeypatch.setattr(
        "oilab.worker.WorkerApi",
        lambda *args, **kwargs: WorkerApi(
            *args,
            transport=httpx.MockTransport(respond),
            storage_transport=httpx.MockTransport(lambda request: httpx.Response(404)),
            retries=0,
            **kwargs,
        ),
    )


def models(*rows: dict):
    return lambda request: httpx.Response(200, json={"worker": {"id": "w1", "name": "시험 장비"}, "models": list(rows)})


def model(model_id: str, published: bool = True) -> dict:
    return {
        "id": model_id,
        "name": "m",
        "status": "published",
        "currentVersionId": "ver-1" if published else None,
        "concurrency": 1,
        "modelFingerprint": "0" * 64,
    }


def test_an_unreachable_api_ends_with_a_connection_line(app, capsys, monkeypatch):
    def refuse(request):
        raise httpx.ConnectError("connection refused", request=request)

    serve(monkeypatch, refuse)
    assert cli.main(["test", "app:worker"]) == 1
    err = capsys.readouterr().err
    assert last_line(err).startswith("연결 실패: ")
    assert "Traceback" not in err


def test_any_other_failure_keeps_the_traceback_and_ends_with_a_fixed_line(app, capsys):
    (app / "broken.py").write_text("raise RuntimeError('boom')\n", encoding="utf-8")
    assert cli.main(["fingerprint", "broken:worker"]) == 1
    err = capsys.readouterr().err
    assert "Traceback" in err
    assert last_line(err) == "오류: RuntimeError"


def test_a_settings_error_the_cli_already_handled_still_exits_1(app, capsys, monkeypatch):
    # Negative control: the existing settings line is unchanged.
    monkeypatch.delenv("OILAB_API_URL", raising=False)
    monkeypatch.delenv("OILAB_SERVICE_KEY", raising=False)
    monkeypatch.delenv("OILAB_SERVICE_KEY_FILE", raising=False)
    assert cli.main(["test", "app:worker"]) == 1
    assert last_line(capsys.readouterr().err) == "설정 오류 [SERVICE_KEY_MISSING] 서비스 키 없음 · OILAB_SERVICE_KEY_FILE 또는 OILAB_SERVICE_KEY 설정 필요"


def test_a_failed_check_ends_stderr_with_a_fixed_line(app, capsys, monkeypatch):
    serve(monkeypatch, models(model("model-1", published=False)))
    assert cli.main(["test", "app:worker"]) == 1
    captured = capsys.readouterr()
    assert captured.out.strip() == "model-1  게시된 실행 버전 없음"
    assert last_line(captured.err) == "점검 실패: 문제가 있는 모델 1개"


def test_a_key_with_no_models_ends_stderr_with_a_fixed_line(app, capsys, monkeypatch):
    serve(monkeypatch, models())
    assert cli.main(["test", "app:worker"]) == 1
    captured = capsys.readouterr()
    assert captured.out.strip() == "이 키로 받을 모델 없음"
    assert last_line(captured.err) == "점검 실패: 이 키로 받을 모델 없음"


def test_a_passing_check_leaves_stderr_without_a_failure_line(app, capsys, monkeypatch):
    # Negative control: exit code 0 adds no failure line. The API pins the fingerprint the worker reports.
    assert cli.main(["fingerprint", "app:worker"]) == 0
    pinned = json.loads(capsys.readouterr().out)["fingerprint"]
    serve(monkeypatch, models({**model("model-1"), "modelFingerprint": pinned}))
    assert cli.main(["test", "app:worker"]) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == "model-1  정상"
    assert "점검 실패" not in captured.err
    assert captured.err == "서비스 키로 실행 · 시험 장비\n"


@pytest.mark.parametrize(
    ("status", "code", "line"),
    [
        (401, "UNAUTHENTICATED", "키 인증 실패: 키가 삭제되었거나 만료됨. 운영자에게 키 재발급 요청 필요"),
        (403, "FORBIDDEN", "처리할 수 있는 모델 없음 · 서비스 키 권한 확인 [403 FORBIDDEN]"),
    ],
)
def test_a_refused_key_ends_with_its_fixed_line(app, capsys, monkeypatch, status, code, line):
    serve(monkeypatch, lambda request: httpx.Response(status, json={"code": code, "details": {}, "requestId": "r"}))
    assert cli.main(["test", "app:worker"]) == 1
    assert last_line(capsys.readouterr().err) == line


def test_fingerprint_for_a_command_model_uses_its_files(app, capsys):
    (app / "run.R").write_text("cat('x')\n", encoding="utf-8")
    (app / "rmodel.py").write_text(
        "from oilab import Worker\n"
        "worker = Worker(model_files=['shared.json'])\n"
        "worker.command('model-r', ['Rscript', 'run.R'], model_files=['run.R'])\n",
        encoding="utf-8",
    )
    assert cli.main(["fingerprint", "rmodel:worker", "--model", "model-r"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert [row["name"] for row in out["weightFingerprints"]["files"]] == ["run.R"]


def test_fingerprint_reads_each_model_file_once(app, capsys, monkeypatch):
    import oilab.fingerprint as fp  # noqa: PLC0415

    seen = []
    original = fp.file_sha256

    def counting(path):
        seen.append(path.name)
        return original(path)

    monkeypatch.setattr(fp, "file_sha256", counting)
    assert cli.main(["fingerprint", "app:worker"]) == 0
    assert seen == ["shared.json"]


def test_an_api_answer_without_an_error_code_ends_with_the_status_alone(app, capsys, monkeypatch):
    serve(monkeypatch, lambda request: httpx.Response(502, text="Bad Gateway"))
    assert cli.main(["test", "app:worker"]) == 1
    assert last_line(capsys.readouterr().err) == "API 오류: 502"


@pytest.mark.parametrize(("command", "code"), [("run", 0), ("once", 130), ("test", 130)])
def test_a_stop_signal_while_starting_up(app, monkeypatch, command, code):
    # run treats a stop signal as a normal stop at any point; the other commands report the interruption.
    def interrupted(self):
        raise KeyboardInterrupt

    monkeypatch.setattr("oilab.worker.Worker._api", interrupted)
    assert cli.main([command, "app:worker"]) == code
