"""The worker against a fake API: one handler, and the SDK leases, extends, uploads and reports.

Expected values come from the worker API contract: what the API accepts and what a report must carry.
The digests are written out by hand from the canonical rules, not computed by the SDK.
"""

import hashlib
import json
import logging
import os
import signal
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

import handlers
import reimport_handlers
from fake_api import FakeApi
from oilab import Worker
from oilab.worker import WorkerConfigError, _Slot
from oilab._api import ApiError, WorkerApi

WEIGHT = b'{"w": 1}'
WEIGHT_SHA = hashlib.sha256(WEIGHT).hexdigest()
# {"image": null, "files": [["model.json", sha]]} with keys sorted and no spaces.
FINGERPRINT = hashlib.sha256(f'{{"files":[["model.json","{WEIGHT_SHA}"]],"image":null}}'.encode()).hexdigest()
IMAGE = b"\x89PNG fake image bytes"
IMAGE_SHA = hashlib.sha256(IMAGE).hexdigest()


def sha_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def attempt(input_value: dict, input_text: str, **extra) -> dict:
    return {
        "id": "att-1",
        "attemptNo": 1,
        "runId": "run-1",
        "modelId": "model-1",
        "versionId": "ver-1",
        "purpose": "try",
        "input": input_value,
        "inputSha256": sha_text(input_text),
        "modelFingerprint": FINGERPRINT,
        "leaseToken": "t" * 43,
        "leaseSeconds": 60,
        "leaseExpiresAt": "2099-01-01T00:00:00Z",
        "runDeadlineAt": "2099-01-01T00:00:00Z",
        **extra,
    }


MODEL = {
    "id": "model-1",
    "name": "m",
    "status": "published",
    "currentVersionId": "ver-1",
    "concurrency": 1,
    "modelFingerprint": FINGERPRINT,
}


@pytest.fixture
def base(tmp_path):
    (tmp_path / "model.json").write_bytes(WEIGHT)
    return tmp_path


def fake_api(fake: FakeApi) -> WorkerApi:
    return WorkerApi(
        "https://api.test",
        fake.key,
        transport=httpx.MockTransport(fake.api),
        storage_transport=httpx.MockTransport(fake.storage),
        retries=2,
        backoff=0,
    )


def make_worker(base, fake: FakeApi, handler, *, setup=None, **options) -> Worker:
    worker = Worker(model_files=["model.json"], base_dir=base, work_dir=base, **options)
    if handler is not None:
        worker.handler()(handler)
    if setup:
        worker.setup(setup)
    worker._api = lambda: fake_api(fake)  # noqa: SLF001 - tests swap the network for the fake API
    return worker


def test_one_run_downloads_inputs_runs_the_handler_uploads_the_file_and_completes(base):
    value = {
        "image": {"fileId": "file-image", "sha256": IMAGE_SHA},
        "samples": [{"t": 21.5}, {"t": 1e21}],
        "note": "x",
    }
    text = f'{{"image":{{"fileId":"file-image","sha256":"{IMAGE_SHA}"}},"note":"x","samples":[{{"t":21.5}},{{"t":1e+21}}]}}'
    fake = FakeApi(
        models=[MODEL],
        attempts=[attempt(value, text)],
        files={"image": {"name": "leaf.png", "mediaType": "image/png", "content": IMAGE, "sha256": IMAGE_SHA, "scanned": False}},
    )
    worker = make_worker(base, fake, handlers.echo, setup=handlers.load)
    assert worker.once() == "run-1"
    [complete] = fake.bodies("complete")
    mask = IMAGE + b"-mask"
    assert complete["output"] == {
        "count": 4,
        "scanned": False,
        "mask": {"fileId": "out-mask", "sha256": hashlib.sha256(mask).hexdigest()},
        "media": "image/png",
    }
    assert complete["inputSha256"] == sha_text(text)
    assert complete["modelFingerprint"] == FINGERPRINT
    assert complete["leaseToken"] == "t" * 43
    assert fake.uploads == {"out-mask": mask}
    [upload] = fake.bodies("files")
    assert upload["item"] == "mask" and upload["mediaType"] == "image/png" and upload["size"] == len(mask)
    assert fake.bodies("fail") == []
    # The work folder is gone once the report is in.
    assert [p.name for p in base.iterdir()] == ["model.json"]


def test_a_changed_weight_file_is_reported_as_is(base):
    # The API decides FINGERPRINT_MISMATCH; the SDK reports what it computed rather than the pinned value.
    (base / "model.json").write_bytes(b'{"w": 2}')
    fake = FakeApi(models=[MODEL], attempts=[attempt({"a": 1, "b": 2}, '{"a":1,"b":2}')])
    make_worker(base, fake, handlers.plain).once()
    [complete] = fake.bodies("complete")
    assert complete["modelFingerprint"] != FINGERPRINT
    assert complete["output"] == {"sum": 3}


def test_handler_error_is_a_closed_code_and_the_message_stays_local(base):
    fake = FakeApi(models=[MODEL], attempts=[attempt({"note": "farm-17"}, '{"note":"farm-17"}')])
    make_worker(base, fake, handlers.refuse).once()
    assert fake.bodies("fail") == [{"leaseToken": "t" * 43, "code": "unsupported-input"}]
    assert fake.bodies("complete") == []


def test_a_summary_leaves_only_when_the_handler_wrote_one(base):
    # The summary is text the institution wrote for sending; the error message (with input values) stays local.
    fake = FakeApi(models=[MODEL], attempts=[attempt({"note": "farm-17"}, '{"note":"farm-17"}')])
    make_worker(base, fake, handlers.refuse_with_summary).once()
    assert fake.bodies("fail") == [{"leaseToken": "t" * 43, "code": "resource-exhausted", "summary": "GPU 메모리 부족"}]


def test_any_other_exception_is_model_error_without_a_summary(base):
    fake = FakeApi(models=[MODEL], attempts=[attempt({"a": 1}, '{"a":1}')])
    make_worker(base, fake, handlers.crash).once()
    assert fake.bodies("fail") == [{"leaseToken": "t" * 43, "code": "model-error"}]


def test_an_output_file_outside_the_output_folder_is_refused(base):
    fake = FakeApi(models=[MODEL], attempts=[attempt({"a": 1}, '{"a":1}')])
    make_worker(base, fake, handlers.escape).once()
    assert fake.bodies("files") == [] and fake.uploads == {}
    assert fake.bodies("fail") == [{"leaseToken": "t" * 43, "code": "model-error"}]


def test_nan_output_is_refused(base):
    fake = FakeApi(models=[MODEL], attempts=[attempt({"a": 1}, '{"a":1}')])
    make_worker(base, fake, handlers.not_a_number).once()
    assert fake.bodies("fail") == [{"leaseToken": "t" * 43, "code": "model-error"}]


def test_a_downloaded_input_with_another_digest_is_input_unreadable(base):
    value = {"image": {"fileId": "file-image", "sha256": IMAGE_SHA}}
    fake = FakeApi(
        models=[MODEL],
        attempts=[attempt(value, f'{{"image":{{"fileId":"file-image","sha256":"{IMAGE_SHA}"}}}}')],
        files={"image": {"name": "a.png", "mediaType": "image/png", "content": b"other", "sha256": IMAGE_SHA}},
    )
    make_worker(base, fake, handlers.echo, setup=handlers.load).once()
    assert fake.bodies("fail") == [{"leaseToken": "t" * 43, "code": "input-unreadable"}]


def test_institution_input_is_checked_against_its_digest(base):
    (base / "local.csv").write_bytes(b"t\n1\n")
    good = hashlib.sha256(b"t\n1\n").hexdigest()
    for digest, reported in ((good, "complete"), ("0" * 64, "fail")):
        value = {"table": {"institutionRef": "plot-3", "sha256": digest}}
        text = '{"table":{"institutionRef":"plot-3","sha256":"' + digest + '"}}'
        fake = FakeApi(models=[MODEL], attempts=[attempt(value, text)])
        make_worker(base, fake, handlers.read_local, local_inputs={"plot-3": "local.csv"}).once()
        if reported == "complete":
            assert fake.bodies("complete")[0]["output"] == {"rows": 1, "scanned": None}
        else:
            assert fake.bodies("fail") == [{"leaseToken": "t" * 43, "code": "input-unreadable"}]


def test_the_reported_input_digest_is_computed_from_what_arrived(base):
    # The lease says one digest, the input says another: the SDK reports the input's, and the API fails the run.
    fake = FakeApi(models=[MODEL], attempts=[{**attempt({"a": 1, "b": 2}, "ignored"), "inputSha256": "0" * 64}])
    make_worker(base, fake, handlers.plain).once()
    assert fake.bodies("complete")[0]["inputSha256"] == sha_text('{"a":1,"b":2}')


def test_lost_lease_on_complete_does_not_stop_the_worker(base):
    fake = FakeApi(models=[MODEL], attempts=[attempt({"a": 1, "b": 2}, '{"a":1,"b":2}')])
    fake.complete_error = (409, "RESEARCH_MODEL_LEASE_LOST")
    assert make_worker(base, fake, handlers.plain).once() == "run-1"
    assert len(fake.bodies("complete")) == 1


def test_a_lost_lease_response_is_retried_with_the_same_request_id_and_secret(base):
    fake = FakeApi(models=[MODEL], attempts=[attempt({"a": 1, "b": 2}, '{"a":1,"b":2}')])
    fake.lease_failures = 1
    make_worker(base, fake, handlers.plain).once()
    first, second = fake.bodies("lease")[:2]
    assert first["leaseRequestId"] == second["leaseRequestId"]
    assert first["leaseSecret"] == second["leaseSecret"]
    assert len(fake.bodies("complete")) == 1


def test_a_cancel_notice_on_extend_stops_the_handler_and_nothing_is_reported(base):
    fake = FakeApi(models=[MODEL], attempts=[attempt({"a": 1}, '{"a":1}', leaseSeconds=3)])
    fake.extend_answer = {"leaseExpiresAt": "2099-01-01T00:00:00Z", "runDeadlineAt": "2099-01-01T00:00:00Z", "cancelled": True}
    make_worker(base, fake, handlers.wait_for_cancel).once()
    assert len(fake.bodies("extend")) >= 1
    assert fake.bodies("complete") == [] and fake.bodies("fail") == []


def soon(seconds: float) -> str:
    """A run deadline that is still ahead when the attempt is handed to the handler and passes while it runs."""
    return datetime.fromtimestamp(time.time() + seconds, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def test_a_handler_past_the_run_deadline_is_ended_and_not_reported(base, monkeypatch):
    monkeypatch.setattr("oilab.worker.STOP_GRACE_SECONDS", 1)
    fake = FakeApi(models=[MODEL], attempts=[attempt({"a": 1}, '{"a":1}', runDeadlineAt=soon(2))])
    make_worker(base, fake, handlers.hang).once()
    assert (base / "started-run-1").exists()
    assert fake.bodies("complete") == [] and fake.bodies("fail") == []


@pytest.mark.parametrize("handler", [handlers.return_after_deadline, handlers.refuse_after_deadline])
def test_a_handler_that_answers_after_the_run_deadline_is_not_reported(base, monkeypatch, handler):
    # The guide promises that a run stopped by its deadline is not reported, even when the handler still answers.
    monkeypatch.setattr("oilab.worker.STOP_GRACE_SECONDS", 5)
    fake = FakeApi(models=[MODEL], attempts=[attempt({"a": 1}, '{"a":1}', runDeadlineAt=soon(2))])
    assert make_worker(base, fake, handler).once() == "run-1"
    assert (base / "started-run-1").exists()
    assert fake.bodies("files") == [] and fake.bodies("complete") == [] and fake.bodies("fail") == []
    assert fake.uploads == {}


def test_a_handler_that_answers_before_the_run_deadline_is_reported(base):
    # Negative control for the test above: the same handler shape with time left reports normally.
    fake = FakeApi(models=[MODEL], attempts=[attempt({"a": 1, "b": 2}, '{"a":1,"b":2}')])
    make_worker(base, fake, handlers.plain).once()
    assert [body["output"] for body in fake.bodies("complete")] == [{"sum": 3}]


def test_a_key_given_in_code_still_takes_the_key_out_of_the_environment(base, monkeypatch):
    monkeypatch.setenv("OILAB_API_URL", "https://api.test")
    monkeypatch.setenv("OILAB_SERVICE_KEY", "service-key")
    fake = FakeApi(models=[MODEL], attempts=[attempt({"a": 1}, '{"a":1}')])
    worker = Worker(model_files=["model.json"], base_dir=base, work_dir=base, key="service-key")
    worker.handler()(handlers.report_env)
    configured = worker._api  # noqa: SLF001

    def connect():
        configured().close()
        return fake_api(fake)

    worker._api = connect  # noqa: SLF001
    assert worker.once() == "run-1"
    assert fake.bodies("complete")[0]["output"] == {"key": "absent"}
    assert not {"OILAB_SERVICE_KEY", "OILAB_SERVICE_KEY_FILE", "OILAB_WORKER_KEY"}.intersection(os.environ)


def run_on_one_slot(worker: Worker, fake: FakeApi, attempts: list[dict]) -> None:
    """Process attempts one after another on one handler process, as `run` does with one slot."""
    api = fake_api(fake)
    slot = _Slot(worker._registry)  # noqa: SLF001
    try:
        for item in attempts:
            worker._process(api, slot, item)  # noqa: SLF001
    finally:
        slot.stop()
        api.close()


def test_a_quick_handler_is_not_run_for_an_attempt_already_past_its_deadline(base):
    # A warm handler process answers within the first poll, before any stop notice: the deadline is checked first.
    fake = FakeApi(models=[MODEL], attempts=[])
    worker = make_worker(base, fake, handlers.marked_sum)
    warm = attempt({"a": 1, "b": 2}, '{"a":1,"b":2}')
    late = attempt({"a": 1, "b": 2}, '{"a":1,"b":2}', id="att-2", runId="run-2", runDeadlineAt="2000-01-01T00:00:00Z")
    run_on_one_slot(worker, fake, [warm, late])
    assert [body["output"] for body in fake.bodies("complete")] == [{"sum": 3}]
    assert fake.bodies("fail") == []
    assert (base / "started-run-1").exists() and not (base / "started-run-2").exists()


def test_the_next_run_on_the_same_slot_reports_after_a_deadline_stop(base, monkeypatch):
    monkeypatch.setattr("oilab.worker.STOP_GRACE_SECONDS", 5)
    other = {**MODEL, "id": "model-2"}
    fake = FakeApi(models=[MODEL, other], attempts=[])
    worker = make_worker(base, fake, None)
    worker.handler("model-1")(handlers.return_after_deadline)
    worker.handler("model-2")(handlers.plain)
    stopped = attempt({"a": 1}, '{"a":1}', runDeadlineAt=soon(2))
    following = attempt({"a": 1, "b": 2}, '{"a":1,"b":2}', id="att-2", runId="run-2", modelId="model-2")
    run_on_one_slot(worker, fake, [stopped, following])
    # The first run really ran and got the stop notice; the second one, on the same process, reports.
    assert (base / "started-run-1").exists()
    assert [body["output"] for body in fake.bodies("complete")] == [{"sum": 3}]


def test_a_deadline_that_passes_during_setup_keeps_the_handler_from_starting(base, monkeypatch):
    # The attempt is handed over in time, but loading the model outlasts the deadline: the handler must not start.
    monkeypatch.setattr("oilab.worker.STOP_GRACE_SECONDS", 8)
    fake = FakeApi(models=[MODEL], attempts=[])
    worker = make_worker(base, fake, handlers.marked_sum, setup=handlers.slow_setup)
    late = attempt({"a": 1, "b": 2}, '{"a":1,"b":2}', runDeadlineAt=soon(2))
    following = attempt({"a": 1, "b": 2}, '{"a":1,"b":2}', id="att-2", runId="run-2")
    run_on_one_slot(worker, fake, [late, following])
    assert not (base / "started-run-1").exists()
    assert (base / "started-run-2").exists()
    assert [body["output"] for body in fake.bodies("complete")] == [{"sum": 3}]


@pytest.mark.parametrize("register", ["module", "setup_and_command"])
def test_a_key_put_back_in_the_handler_process_does_not_reach_the_handler_or_a_command(base, monkeypatch, register):
    script = (
        "import json, os; "
        "json.dump({'key': 'present' if any(k in os.environ for k in ('OILAB_SERVICE_KEY', 'OILAB_SERVICE_KEY_FILE', 'OILAB_WORKER_KEY')) else 'absent'}, open(os.environ['OILAB_OUTPUT_JSON'], 'w'))"
    )
    fake = FakeApi(models=[MODEL], attempts=[attempt({"a": 1}, '{"a":1}')])
    worker = make_worker(base, fake, None)
    if register == "module":
        monkeypatch.setenv("OILAB_TEST_PUT_KEY_BACK", "1")
        worker.handler()(reimport_handlers.report_env)
    else:
        monkeypatch.setenv("OILAB_TEST_PUT_KEY_BACK", "1")
        worker.setup(reimport_handlers.setup_that_loads_dotenv)
        worker.command(None, [sys.executable, "-c", script])
    assert worker.once() == "run-1"
    assert fake.bodies("complete")[0]["output"] == {"key": "absent"}


@pytest.mark.parametrize("source", ["OILAB_SERVICE_KEY", "OILAB_SERVICE_KEY_FILE"])
def test_the_key_given_in_code_wins_and_the_environment_key_is_still_removed(base, monkeypatch, source):
    monkeypatch.setenv("OILAB_API_URL", "https://api.test")
    monkeypatch.setenv("OILAB_WORKER_KEY", "unused")
    monkeypatch.setenv(source, "unused")
    worker = Worker(model_files=["model.json"], base_dir=base, key="code-key")
    api = worker._api()  # noqa: SLF001
    try:
        assert api._client.headers["authorization"] == "Bearer code-key"  # noqa: SLF001
    finally:
        api.close()
    assert not {"OILAB_SERVICE_KEY", "OILAB_SERVICE_KEY_FILE", "OILAB_WORKER_KEY"}.intersection(os.environ)


@pytest.mark.parametrize("key", ["abc\r\n", "abc\ndef", "abc\x00"])
def test_a_key_with_a_line_break_or_control_character_is_refused_without_echoing_it(base, monkeypatch, key):
    monkeypatch.setenv("OILAB_API_URL", "https://api.test")
    worker = Worker(model_files=["model.json"], base_dir=base, key=key)
    with pytest.raises(WorkerConfigError) as caught:
        worker._api()  # noqa: SLF001
    assert "abc" not in str(caught.value)


def test_a_plain_key_is_accepted(base, monkeypatch):
    # Negative control for the refusal above.
    monkeypatch.setenv("OILAB_API_URL", "https://api.test")
    Worker(model_files=["model.json"], base_dir=base, key="plain-key")._api().close()  # noqa: SLF001


def test_start_refuses_a_key_whose_model_has_no_handler(base):
    other = {**MODEL, "id": "model-2"}
    fake = FakeApi(models=[MODEL, other], attempts=[])
    worker = Worker(model_files=["model.json"], base_dir=base)
    worker.handler("model-1")(handlers.plain)
    worker._api = lambda: WorkerApi("https://api.test", fake.key, transport=httpx.MockTransport(fake.api))  # noqa: SLF001
    with pytest.raises(Exception, match="model-2"):
        worker.once()
    assert fake.bodies("lease") == []


def test_check_reports_handler_and_fingerprint_per_model(base):
    stale = {**MODEL, "id": "model-2", "modelFingerprint": "f" * 64}
    unpublished = {**MODEL, "id": "model-3", "currentVersionId": None, "modelFingerprint": None}
    fake = FakeApi(models=[MODEL, stale, unpublished], attempts=[])
    worker = make_worker(base, fake, handlers.plain)
    report = {row["id"]: row for row in worker.check(worker._api())}  # noqa: SLF001
    assert report["model-1"]["fingerprintMatches"] is True
    assert report["model-2"]["fingerprintMatches"] is False
    assert report["model-3"]["published"] is False


def test_api_errors_carry_status_and_code():
    def answer(request):
        return httpx.Response(401, json={"code": "UNAUTHENTICATED", "details": {}, "requestId": "r"})

    api = WorkerApi("https://api.test", "k", transport=httpx.MockTransport(answer), retries=0)
    with pytest.raises(ApiError) as caught:
        api.whoami()
    assert (caught.value.status, caught.value.code) == (401, "UNAUTHENTICATED")


IMAGE_VALUE = {"image": {"fileId": "file-image", "sha256": IMAGE_SHA}, "samples": [{"t": 1}]}
IMAGE_TEXT = f'{{"image":{{"fileId":"file-image","sha256":"{IMAGE_SHA}"}},"samples":[{{"t":1}}]}}'


def image_fake(name: str = "leaf.png") -> FakeApi:
    return FakeApi(
        models=[MODEL],
        attempts=[attempt(IMAGE_VALUE, IMAGE_TEXT)],
        files={"image": {"name": name, "mediaType": "image/png", "content": IMAGE, "sha256": IMAGE_SHA}},
    )


def test_signed_storage_urls_and_file_names_stay_out_of_the_logs(base, caplog):
    caplog.set_level(logging.DEBUG)
    fake = image_fake()
    make_worker(base, fake, handlers.echo, setup=handlers.load).once()
    assert len(fake.bodies("complete")) == 1 and fake.uploads
    assert "sig-0123secret" not in caplog.text
    assert "leaf.png" not in caplog.text and "mask.png" not in caplog.text


@pytest.mark.parametrize("url", ["http://api.example.org", "http://10.0.0.5:3102", "ftp://api.example.org"])
def test_plain_http_to_another_machine_is_refused(url):
    with pytest.raises(ValueError, match="HTTPS"):
        WorkerApi(url, "k")


@pytest.mark.parametrize("url", ["https://api.example.org", "http://localhost:3100", "http://127.0.0.1:3100", "http://[::1]:3100"])
def test_https_and_the_local_machine_are_allowed(url):
    WorkerApi(url, "k").close()


def test_plain_http_storage_urls_are_refused_before_any_request(tmp_path):
    seen = []

    def storage(request):
        seen.append(request)
        return httpx.Response(200, content=b"x")

    api = WorkerApi("https://api.test", "k", storage_transport=httpx.MockTransport(storage))
    (tmp_path / "out.bin").write_bytes(b"x")
    with pytest.raises(ValueError, match="HTTPS"):
        api.download("http://storage.example.org/in/x?X-Amz-Signature=s", tmp_path / "in.bin")
    with pytest.raises(ValueError, match="HTTPS"):
        api.upload("http://storage.example.org/out/x?X-Amz-Signature=s", {}, tmp_path / "out.bin")
    assert seen == []


def test_the_service_key_does_not_reach_the_handler_or_a_command(base, monkeypatch):
    monkeypatch.setenv("OILAB_API_URL", "https://api.test")
    monkeypatch.setenv("OILAB_SERVICE_KEY", "service-key")
    script = (
        "import json, os; "
        "json.dump({'key': 'present' if any(k in os.environ for k in ('OILAB_SERVICE_KEY', 'OILAB_SERVICE_KEY_FILE', 'OILAB_WORKER_KEY')) else 'absent'}, open(os.environ['OILAB_OUTPUT_JSON'], 'w'))"
    )
    for register in (
        lambda worker: worker.handler()(handlers.report_env),
        lambda worker: worker.command(None, [sys.executable, "-c", script]),
    ):
        fake = FakeApi(models=[MODEL], attempts=[attempt({"a": 1}, '{"a":1}')])
        worker = Worker(model_files=["model.json"], base_dir=base, work_dir=base)
        register(worker)
        configured = worker._api  # noqa: SLF001

        def connect(configured=configured, fake=fake):
            configured().close()  # reads OILAB_API_URL and OILAB_SERVICE_KEY as `oilab-worker` does
            return fake_api(fake)

        worker._api = connect  # noqa: SLF001
        assert worker.once() == "run-1"
        assert fake.bodies("complete")[0]["output"] == {"key": "absent"}
        monkeypatch.setenv("OILAB_SERVICE_KEY", "service-key")


@pytest.mark.parametrize("concurrency", [1, 2])
def test_run_stops_with_the_auth_error_when_the_key_is_refused(base, concurrency):
    fake = FakeApi(models=[MODEL], attempts=[])
    fake.lease_error = (401, "UNAUTHENTICATED")
    worker = make_worker(base, fake, handlers.plain, concurrency=concurrency)
    started = time.monotonic()
    with pytest.raises(ApiError) as caught:
        worker.run()
    assert caught.value.status == 401
    assert time.monotonic() - started < 20


def test_an_empty_inline_table_is_a_table(base):
    fake = FakeApi(models=[MODEL], attempts=[attempt({"samples": []}, '{"samples":[]}')])
    make_worker(base, fake, handlers.count_rows).once()
    assert fake.bodies("complete")[0]["output"] == {"rows": 0}


def test_output_files_are_streamed_with_their_length(base, monkeypatch):
    def refuse(self, *args, **kwargs):
        raise AssertionError("output files are not read whole into memory")

    monkeypatch.setattr(Path, "read_bytes", refuse)
    fake = image_fake()
    make_worker(base, fake, handlers.echo, setup=handlers.load).once()
    mask = IMAGE + b"-mask"
    assert fake.uploads == {"out-mask": mask}
    [headers] = fake.headers_seen
    assert headers["content-length"] == str(len(mask)) and "transfer-encoding" not in headers
    # httpx times each socket write; a slow link gets the same 300 seconds per piece as a download.
    assert fake_api(fake)._storage.timeout.write == 300.0  # noqa: SLF001


@pytest.mark.parametrize("name", ["..", ".", ""])
def test_an_input_file_named_like_a_folder_is_saved_under_a_plain_name(base, name):
    fake = image_fake(name)
    make_worker(base, fake, handlers.echo, setup=handlers.load).once()
    assert len(fake.bodies("complete")) == 1


def test_an_output_file_can_name_its_media_type(base):
    fake = FakeApi(models=[MODEL], attempts=[attempt({"a": 1}, '{"a":1}')])
    make_worker(base, fake, handlers.custom_media).once()
    [upload] = fake.bodies("files")
    assert upload["mediaType"] == "application/x-oilab-test" and upload["name"] == "report.bin"
    assert fake.uploads == {"out-report": b"payload"}


def test_an_empty_output_file_fails_without_asking_for_an_upload(base):
    fake = FakeApi(models=[MODEL], attempts=[attempt({"a": 1}, '{"a":1}')])
    make_worker(base, fake, handlers.empty_output).once()
    assert fake.bodies("files") == []
    assert fake.bodies("fail") == [{"leaseToken": "t" * 43, "code": "model-error"}]


def test_an_output_file_the_api_refuses_fails_the_run_instead_of_waiting_for_the_lease(base):
    fake = FakeApi(models=[MODEL], attempts=[attempt({"a": 1}, '{"a":1}')])
    fake.file_error = (400, "FILE_TYPE_NOT_ALLOWED")
    make_worker(base, fake, handlers.text_file_output).once()
    assert fake.uploads == {}
    assert fake.bodies("fail") == [{"leaseToken": "t" * 43, "code": "model-error"}]


def test_an_unreadable_institution_input_fails_as_input_unreadable(base):
    local = base / "local.csv"
    local.write_bytes(b"t\n1\n")
    digest = hashlib.sha256(b"t\n1\n").hexdigest()
    local.chmod(0)
    try:
        value = {"table": {"institutionRef": "plot-3", "sha256": digest}}
        text = '{"table":{"institutionRef":"plot-3","sha256":"' + digest + '"}}'
        fake = FakeApi(models=[MODEL], attempts=[attempt(value, text)])
        make_worker(base, fake, handlers.read_local, local_inputs={"plot-3": "local.csv"}).once()
        assert fake.bodies("fail") == [{"leaseToken": "t" * 43, "code": "input-unreadable"}]
    finally:
        local.chmod(0o600)


def test_a_cancel_notice_during_the_download_stops_the_run_before_the_handler(base):
    fake = image_fake()
    fake.queue[0]["leaseSeconds"] = 3
    fake.extend_answer = {"leaseExpiresAt": "2099-01-01T00:00:00Z", "runDeadlineAt": "2099-01-01T00:00:00Z", "cancelled": True}
    fake.download_delay = 2.0
    make_worker(base, fake, handlers.mark_ran).once()
    assert len(fake.bodies("extend")) >= 1
    assert not (base / "handler-ran").exists()
    assert fake.bodies("complete") == [] and fake.bodies("fail") == []


def test_the_handler_stops_once_the_last_granted_lease_has_ended(base):
    # The extensions do not get through: past the lease the API refuses the report anyway, so the work stops.
    soon = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 2))
    fake = FakeApi(models=[MODEL], attempts=[attempt({"a": 1}, '{"a":1}', leaseSeconds=3, leaseExpiresAt=soon)])
    fake.extend_fails = True
    make_worker(base, fake, handlers.wait_for_cancel).once()
    assert fake.bodies("complete") == [] and fake.bodies("fail") == []


def test_a_command_that_ignores_the_stop_signal_is_ended_with_its_handler(base, monkeypatch):
    monkeypatch.setattr("oilab.worker.STOP_GRACE_SECONDS", 1)
    pid_file = base / "command.pid"
    script = (
        "import os, signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
        f"open({str(pid_file)!r}, 'w').write(str(os.getpid())); time.sleep(60)"
    )
    fake = FakeApi(models=[MODEL], attempts=[attempt({"a": 1}, '{"a":1}', leaseSeconds=3)])
    fake.extend_answer = {"leaseExpiresAt": "2099-01-01T00:00:00Z", "runDeadlineAt": "2099-01-01T00:00:00Z", "cancelled": True}
    worker = make_worker(base, fake, None)
    worker.command(None, [sys.executable, "-c", script])
    worker.once()
    pid = int(pid_file.read_text())
    try:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and _alive(pid):
            time.sleep(0.1)
        assert not _alive(pid)
    finally:
        if _alive(pid):
            os.kill(pid, signal.SIGKILL)
    assert fake.bodies("complete") == [] and fake.bodies("fail") == []


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # A killed process waiting for its parent to collect it is gone for this purpose.
    try:
        return Path(f"/proc/{pid}/stat").read_text().split()[2] != "Z"
    except OSError:
        return False


def test_a_lost_complete_answer_is_sent_again_with_the_same_body(base):
    fake = FakeApi(models=[MODEL], attempts=[attempt({"a": 1, "b": 2}, '{"a":1,"b":2}')])
    fake.complete_drops = 1
    make_worker(base, fake, handlers.plain).once()
    first, second = fake.bodies("complete")
    assert first == second


def test_text_in_text_out(base):
    fake = FakeApi(models=[MODEL], attempts=[attempt({"prompt": "잎 상태"}, '{"prompt":"잎 상태"}')])
    make_worker(base, fake, handlers.reply).once()
    assert fake.bodies("complete")[0]["output"] == {"answer": "잎 상태"}


def test_a_symlinked_output_file_is_refused(base):
    fake = FakeApi(models=[MODEL], attempts=[attempt({"a": 1}, '{"a":1}')])
    make_worker(base, fake, handlers.symlink_out).once()
    assert fake.bodies("files") == [] and fake.uploads == {}
    assert fake.bodies("fail") == [{"leaseToken": "t" * 43, "code": "model-error"}]


def test_a_command_writes_values_and_files(base):
    script = (
        "import json, os; d = os.environ['OILAB_OUTPUT_DIR']; "
        "inputs = json.load(open(os.environ['OILAB_INPUT_JSON'])); "
        "open(os.path.join(d, 'r.txt'), 'w').write('ok'); "
        "json.dump({'sum': inputs['a'] + inputs['b'], 'report': {'file': 'r.txt'}}, open(os.environ['OILAB_OUTPUT_JSON'], 'w'))"
    )
    fake = FakeApi(models=[MODEL], attempts=[attempt({"a": 1, "b": 2}, '{"a":1,"b":2}')])
    worker = make_worker(base, fake, None)
    worker.command(None, [sys.executable, "-c", script])
    worker.once()
    output = fake.bodies("complete")[0]["output"]
    assert output["sum"] == 3 and output["report"]["fileId"] == "out-report"
    assert fake.uploads == {"out-report": b"ok"}


@pytest.mark.parametrize(("source", "code"), [
    ("file", None), ("file_only", None), ("value", None), ("conflict", "SERVICE_KEY_CONFLICT"),
    ("explicit_conflict", "SERVICE_KEY_CONFLICT"),
    ("missing", "SERVICE_KEY_FILE_INVALID"), ("invalid", "SERVICE_KEY_FILE_INVALID"),
    ("empty_id", "SERVICE_KEY_FILE_INVALID"), ("empty_secret", "SERVICE_KEY_FILE_INVALID"),
    ("insecure", "SERVICE_KEY_FILE_INVALID"), ("wrong_api", "SERVICE_KEY_API_MISMATCH"), ("unset", "SERVICE_KEY_MISSING"),
    ("empty", "SERVICE_KEY_MISSING"), ("whitespace", "SERVICE_KEY_INVALID"),
    ("control", "SERVICE_KEY_INVALID"),
])
def test_service_credentials_are_exclusive_and_bound_to_the_api(base, monkeypatch, source, code):
    url = "https://api.test"
    path = base / "service.json"
    secret = "axk_fixture_" + sha_text("synthetic")
    data = {"keyId": "fixture", "secret": secret, "apiUrl": url, "serviceName": "test",
            "organizationId": None, "createdAt": "2026-12-14T00:00:00Z"}
    if source == "insecure":
        data["apiUrl"] = "http://api.test"
    if source == "wrong_api":
        data["apiUrl"] = "https://other.test"
    if source == "empty_id":
        data["keyId"] = ""
    if source == "empty_secret":
        data["secret"] = ""
    if source != "missing":
        path.write_text("{" if source == "invalid" else json.dumps(data), encoding="utf-8")
        path.chmod(0o600)
    monkeypatch.setenv("OILAB_WORKER_KEY", "unused")
    if source != "file_only":
        monkeypatch.setenv("OILAB_API_URL", url)
    if source not in ("value", "unset", "empty", "whitespace", "control"):
        monkeypatch.setenv("OILAB_SERVICE_KEY_FILE", str(path))
    if source in ("value", "conflict", "explicit_conflict", "whitespace", "control", "empty"):
        monkeypatch.setenv("OILAB_SERVICE_KEY", {"empty": "", "control": "bad\n", "whitespace": " "}.get(source, secret))
    worker = Worker(model_files=["model.json"], base_dir=base, key="explicit" if source == "explicit_conflict" else None)
    if code:
        with pytest.raises(WorkerConfigError) as caught:
            worker._api()
        assert caught.value.code == code
        assert secret not in str(caught.value)
    else:
        api = worker._api()
        try:
            assert api._client.headers["authorization"] == "Bearer " + secret
        finally:
            api.close()
    assert not {"OILAB_SERVICE_KEY", "OILAB_SERVICE_KEY_FILE", "OILAB_WORKER_KEY"}.intersection(os.environ)


def test_registration_reports_only_declared_model_metadata_before_leasing(base):
    fake = FakeApi(models=[MODEL], attempts=[])
    worker = make_worker(base, fake, None)
    worker.handler(report={"secondsPerItem": 2.4, "concurrency": 1, "gpu": "CPU"})(handlers.echo)
    api = fake_api(fake)
    worker._start_check(api)
    api.lease("lease-registration", "a" * 43, 0)
    api.close()
    assert [name for name, _ in fake.calls][:3] == ["whoami", "model-report", "lease"]
    [body] = fake.bodies("model-report")
    assert body["handler"] == "handlers.echo"
    assert body["secondsPerItem"] == 2.4
    assert body["weightFingerprints"]["files"][0]["name"] == "model.json"
    assert str(base) not in json.dumps(body)
    with pytest.raises(WorkerConfigError):
        worker.handler("extra", report={"environment": {"key": "not allowed"}})(handlers.echo)


def test_report_hides_local_directories_and_accepts_previously_pinned_relative_paths(base):
    for folder in ("left", "right"):
        (base / folder).mkdir()
        (base / folder / "model.json").write_bytes(WEIGHT)
    worker = Worker(model_files=["left/model.json", "right/model.json"], base_dir=base)
    worker.handler()(handlers.echo)
    files = worker.model_report("model-1")["weightFingerprints"]["files"]
    assert len({row["name"] for row in files}) == 2
    assert all("/" not in row["name"] and "left" not in row["name"] for row in files)
    old = sha_text(f'{{"files":[["left/model.json","{WEIGHT_SHA}"],["right/model.json","{WEIGHT_SHA}"]],"image":null}}')
    assert worker._pinned_fingerprint("model-1", old) == old
    (base / "left/model.json").write_bytes(b"changed")
    assert worker._pinned_fingerprint("model-1", old) != old


@pytest.mark.parametrize("status", [400, 403, 404, 503, None])
def test_registration_failure_does_not_stop_the_next_report_or_lease(base, status, caplog):
    fake = FakeApi(models=[MODEL, {**MODEL, "id": "model-2"}], attempts=[])
    worker = make_worker(base, fake, handlers.echo)

    def respond(request):
        if request.url.path.endswith("/model-1/report"):
            if status is None:
                raise httpx.ConnectError("private transport details")
            return httpx.Response(status, json={"code": "private-code"})
        return fake.api(request)

    api = WorkerApi("https://api.test", fake.key, transport=httpx.MockTransport(respond), retries=1, backoff=0)
    try:
        worker._start_check(api)
        api.lease("lease-registration", "a" * 43, 0)
    finally:
        api.close()
    assert [name for name, _ in fake.calls] == ["whoami", "model-report", "lease"]
    assert ("model-1" in caplog.text) == (status not in (403, 404))
    assert "private" not in caplog.text


def test_unserializable_model_report_does_not_block_other_models(base):
    fake = FakeApi(models=[MODEL, {**MODEL, "id": "model-2"}], attempts=[])
    worker = make_worker(base, fake, None)
    worker.handler("model-1", report={"seed": object()})(handlers.echo)
    worker.handler("model-2")(handlers.echo)
    api = fake_api(fake)
    try:
        worker._start_check(api)
    finally:
        api.close()
    assert len(fake.bodies("model-report")) == 1


def test_registration_accepts_a_callable_without_a_function_name(base):
    class Predictor:
        def __call__(self, inputs, ctx):
            return {}

    worker = Worker(model_files=["model.json"], base_dir=base)
    worker.handler()(Predictor())
    assert worker.model_report("model-1")["handler"].endswith(".Predictor")
