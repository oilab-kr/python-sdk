"""The handler-based worker. An institution writes one handler function; the worker leases runs, keeps the lease
alive, downloads inputs, uploads output files and reports the result or a closed failure code.

    worker = Worker(model_files=["weights/model.pt", "src/"])   # OILAB_API_URL, OILAB_SERVICE_KEY_FILE

    @worker.handler()
    def predict(inputs, ctx):
        return {"score": 0.7}

Only the API and the file storage are called, both over outgoing HTTPS (plain HTTP is refused except to localhost).
"""

from __future__ import annotations

import json
import logging
import math
import mimetypes
import multiprocessing
import os
import platform
import re
import secrets
import shutil
import signal
import stat
import sys
import tempfile
import threading
import time
import unicodedata
import uuid
from collections import Counter
from collections.abc import Callable, Iterable
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from . import fingerprint as fp
from ._api import ApiError, WorkerApi, require_https
from ._child import Registry, child_main, take_credentials
from ._version import __version__
from .canonical import canonical_json, canonical_sha256
from .values import HandlerError, InputFile, file_ref, handler_inputs

log = logging.getLogger("oilab.worker")

LEASE_WAIT_SECONDS = 25
# After a cancel notice or the run deadline the handler gets this long before its process is ended.
STOP_GRACE_SECONDS = 10
_ABANDONED = ("RESEARCH_MODEL_LEASE_LOST", "RESEARCH_MODEL_ALREADY_REPORTED")


class WorkerConfigError(Exception):
    code = "WORKER_CONFIGURATION_INVALID"


class KeyConfigError(WorkerConfigError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _check_sources(value: str | None, path: str | None) -> None:
    if value and path:
        raise KeyConfigError("SERVICE_KEY_CONFLICT", "서비스 키 설정 중복 · OILAB_SERVICE_KEY_FILE과 OILAB_SERVICE_KEY 중 하나만 설정")


def _read_key_file(path: str, *, systemd_credential: bool = False) -> object:
    if not path.strip() or not path.isprintable():
        raise ValueError
    if os.name != "posix":
        return json.loads(Path(path).read_text(encoding="utf-8"))
    # Check the opened file, including read-only credentials supplied by systemd.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, encoding="utf-8") as stream:
        info = os.fstat(stream.fileno())
        mode = stat.S_IMODE(info.st_mode)
        private = info.st_uid == os.geteuid() and mode in (0o400, 0o600)
        # LoadCredential can grant User= read access via an ACL on a root-owned file.
        systemd_acl = systemd_credential and info.st_uid == 0 and not (mode & (stat.S_IWGRP | stat.S_IWOTH | stat.S_IROTH))
        if not stat.S_ISREG(info.st_mode) or not (private or systemd_acl):
            raise KeyConfigError("SERVICE_KEY_FILE_INVALID", "서비스 키 파일의 소유자와 권한 확인 · 소유자만 읽도록 설정")
        return json.load(stream)


def _file_key(path: str, url: str | None, *, systemd_credential: bool = False) -> tuple[str, str]:
    try:
        data = _read_key_file(path, systemd_credential=systemd_credential)
        if not isinstance(data, dict) or set(data) != {"keyId", "secret", "apiUrl", "serviceName", "organizationId", "createdAt"}:
            raise ValueError
        if any(not isinstance(data[k], str) or not data[k].strip() for k in data if k != "organizationId"):
            raise ValueError
        if data["organizationId"] is not None and (not isinstance(data["organizationId"], str) or not data["organizationId"].strip()):
            raise ValueError
        if not re.fullmatch(r"axk_[^_\s]+_[a-zA-Z0-9_-]+", data["secret"]) or not data["secret"].startswith(f"axk_{data['keyId']}_"):
            raise ValueError
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z", data["createdAt"]):
            raise ValueError
        name = data["serviceName"]
        # The API counts UTF-16 code units and permits Unicode separators in names.
        if any(unicodedata.category(c).startswith("C") for c in name) or len(name.strip().encode("utf-16-le")) // 2 > 80:
            raise ValueError
        if not data["secret"].isascii() or not data["secret"].isprintable():
            raise ValueError
        datetime.fromisoformat(data["createdAt"][:-1] + "+00:00")
        require_https(data["apiUrl"])
        address = httpx.URL(data["apiUrl"])
        if not address.host or address.userinfo or address.query or address.fragment:
            raise ValueError
        if url and httpx.URL(url.rstrip("/") + "/") != httpx.URL(data["apiUrl"].rstrip("/") + "/"):
            raise KeyConfigError("SERVICE_KEY_API_MISMATCH", "서비스 키 파일과 호출할 API 주소가 다름 · OILAB_API_URL 확인")
    except (OSError, ValueError, httpx.InvalidURL, RecursionError):
        raise KeyConfigError("SERVICE_KEY_FILE_INVALID", "서비스 키 파일을 읽을 수 없음 · 경로와 파일 형식 확인") from None
    return data["apiUrl"], data["secret"]


def _authorized_models(api: WorkerApi) -> list[dict]:
    response = api.whoami()
    name = response["worker"].get("name")
    if name:
        print(f"서비스 키로 실행 · {name}", file=sys.stderr)
    return response["models"]


def _parse_time(value: str) -> float:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc).timestamp()


class _Slot:
    """One concurrency slot: one handler process, one run at a time."""

    def __init__(self, registry: Registry):
        self._registry = registry
        self._context = multiprocessing.get_context("spawn")
        self.progress = self._context.Value("d", 0.0)
        self.cancelled = self._context.Event()
        self._process: Any = None
        self._conn: Any = None
        self._job = None

    def _start(self) -> None:
        parent, child = self._context.Pipe()
        self._process = self._context.Process(
            target=child_main, args=(child, self.progress, self.cancelled), daemon=True
        )
        self._process.start()
        child.close()
        self._conn = parent
        try:
            if sys.platform == "win32":
                from ._winjob import Job

                self._job = Job(self._process.sentinel)
            # Unpickling the registry imports the model. Contain it before any user code runs.
            parent.send(self._registry)
        except BaseException:
            self._kill()
            raise

    def stop(self) -> None:
        if self._process is None:
            return
        try:
            self._conn.send(None)
        except OSError:
            pass
        self._process.join(5)
        self._kill()

    def _kill(self) -> None:
        """End the handler process and its process group or Windows job."""
        if self._process is None:
            return
        if self._job is not None:
            self._job.close()
            self._job = None
        else:
            try:
                os.killpg(self._process.pid, signal.SIGKILL)
            except (AttributeError, OSError):
                self._process.kill()
        self._process.join()
        self._conn.close()
        self._process = None

    def execute(self, job: dict, deadline: float) -> dict:
        """Run one job. Returns the child's answer, or {"kind": "stopped"} when the process had to be ended."""
        if self._process is None or not self._process.is_alive():
            self._kill()
            self._start()
        self._conn.send(job)
        stop_at: float | None = None
        while True:
            if self._conn.poll(0.5):
                try:
                    answer = self._conn.recv()
                except EOFError:
                    self._kill()
                    return {"kind": "error", "code": "model-error", "line": ""}
                if self._job is not None and (self.cancelled.is_set() or answer["kind"] == "cancelled"):
                    self._kill()
                return answer
            if not self._process.is_alive():
                self._kill()
                return {"kind": "error", "code": "model-error", "line": ""}
            now = time.time()
            if stop_at is None and (self.cancelled.is_set() or now >= deadline):
                self.cancelled.set()
                stop_at = now + STOP_GRACE_SECONDS
            if stop_at is not None and now >= stop_at:
                self._kill()
                return {"kind": "stopped"}


class Worker:
    def __init__(
        self,
        model_files: Iterable[str] = (),
        *,
        concurrency: int = 1,
        base_dir: str | os.PathLike[str] | None = None,
        local_inputs: dict[str, str] | None = None,
        api_url: str | None = None,
        key: str | None = None,
        work_dir: str | os.PathLike[str] | None = None,
    ):
        if concurrency < 1:
            raise ValueError("concurrency must be 1 or more")
        self.model_files = list(model_files)
        self.concurrency = concurrency
        self.base_dir = Path(base_dir or os.getcwd()).resolve()
        self.local_inputs = dict(local_inputs or {})
        self._api_url = api_url
        self._key = key
        self._work_dir = work_dir
        self._registry = Registry(base_dir=str(self.base_dir))
        self._declarations: dict[str | None, dict] = {}
        self._model_files: dict[str | None, list[str]] = {}
        self._stop = threading.Event()

    # ---------- registration ----------

    def setup(self, fn: Callable[[], Any]) -> Callable[[], Any]:
        """Runs once in each handler process before its first run; the return value is the handler's `state`."""
        self._registry.setup = fn
        return fn

    def handler(self, model_id: str | None = None, *, model_files: Iterable[str] | None = None, report: dict | None = None):
        """Register `fn(inputs, ctx)` or `fn(inputs, ctx, state)` for a model ID, or for every model of the key."""

        def register(fn: Callable[..., dict]) -> Callable[..., dict]:
            self._check_free(model_id)
            self._declarations[model_id] = self._declaration(report)
            self._registry.handlers[model_id] = fn
            if model_files is not None:
                self._model_files[model_id] = list(model_files)
            return fn

        return register

    def command(self, model_id: str | None, argv: list[str], *, model_files: Iterable[str] | None = None, report: dict | None = None) -> None:
        """Run a program for the model: it reads OILAB_INPUT_JSON and writes OILAB_OUTPUT_JSON, exit 0 on success."""
        self._check_free(model_id)
        self._declarations[model_id] = self._declaration(report)
        self._registry.commands[model_id] = list(argv)
        if model_files is not None:
            self._model_files[model_id] = list(model_files)

    @staticmethod
    def _declaration(report: dict | None) -> dict:
        allowed = {"inputs", "outputs", "inputLimits", "preprocessing", "seed", "gpu", "codeVersion",
                   "secondsPerItem", "concurrency", "operatingHours"}
        if report and report.keys() - allowed:
            raise WorkerConfigError("unknown model report field")
        return dict(report or {})

    @staticmethod
    def _report_files(rows: list[dict]) -> list[dict]:
        # Directory trees can contain several files with the same basename.
        # The suffix identifies the declared entry without transmitting its path.
        names = [Path(row["name"]).name for row in rows]
        counts = Counter(names)
        seen: set[str] = set()
        result = []
        for row, name in zip(rows, names):
            if counts[name] > 1:
                name = f"{name}-{fp.sha256_text(row['name'])[:12]}"
            if name in seen:
                raise WorkerConfigError("duplicate model file")
            seen.add(name)
            result.append({**row, "name": name})
        return result

    def _pinned_fingerprint(self, model_id: str, expected: str | None) -> str | None:
        # An existing published version may have been pinned with relative paths.
        rows = self.file_rows(model_id)
        image = self.image_digest()
        legacy = fp.model_fingerprint(image, rows)
        return legacy if legacy == expected else fp.model_fingerprint(image, self._report_files(rows))

    def model_report(self, model_id: str) -> dict:
        """Only explicit declarations and runtime metadata. Never send argv, host names or local paths."""
        return self._build_report(model_id, self.file_rows(model_id), self.image_digest())

    def _build_report(self, model_id: str, rows: list[dict], image: str | None) -> dict:
        target = self._registry.target(model_id)
        if target is None:
            raise WorkerConfigError("no handler for model")
        handler = "command"
        if callable(target):
            name = getattr(target, "__name__", type(target).__name__)
            module = getattr(target, "__module__", type(target).__module__)
            handler = f"{module}.{name}"
        files = self._report_files(rows)
        return {
            **self._declarations.get(model_id, self._declarations.get(None, {})),
            "handler": handler,
            "sdkVersion": __version__,
            "python": platform.python_version(),
            "os": platform.system(),
            "weightFingerprints": {"image": image, "files": files},
        }

    def _check_free(self, model_id: str | None) -> None:
        if model_id in self._registry.handlers or model_id in self._registry.commands:
            raise ValueError("a handler is already registered for this model")

    def has_handler(self, model_id: str) -> bool:
        return self._registry.target(model_id) is not None

    # ---------- fingerprint ----------

    def file_rows(self, model_id: str | None = None) -> list[dict]:
        entries = self._model_files.get(model_id, self._model_files.get(None, self.model_files))
        try:
            return fp.file_rows(entries, self.base_dir)
        except FileNotFoundError as error:
            raise WorkerConfigError(str(error)) from error

    def image_digest(self) -> str | None:
        try:
            return fp.image_digest()
        except ValueError as error:
            raise WorkerConfigError(str(error)) from error

    def fingerprint(self, model_id: str | None = None) -> str | None:
        return fp.model_fingerprint(self.image_digest(), self.file_rows(model_id))

    # ---------- running ----------

    def _api(self) -> WorkerApi:
        url = self._api_url or os.environ.get("OILAB_API_URL")
        value, path = take_credentials()
        _check_sources(value, path)
        if self._key is None:
            if path:
                url, value = _file_key(path, url)
                self._api_url = url
            if not value:
                raise KeyConfigError("SERVICE_KEY_MISSING", "서비스 키 없음 · OILAB_SERVICE_KEY_FILE 또는 OILAB_SERVICE_KEY 설정 필요")
            self._key = value
        if not re.fullmatch(r"[!-~]+", self._key):
            raise KeyConfigError("SERVICE_KEY_INVALID", "서비스 키 값 확인 · 공백과 제어 문자 사용 불가")
        if not url:
            raise WorkerConfigError("OILAB_API_URL is required")
        verify: bool | str = os.environ.get("OILAB_CA_BUNDLE") or True
        try:
            return WorkerApi(url, self._key, verify=verify)
        except ValueError as error:
            raise WorkerConfigError(str(error)) from error

    def check(self, api: WorkerApi | None = None) -> list[dict]:
        """Each model of the key with its handler and fingerprint match (`oilab-worker test`)."""
        own = api is None
        api = api or self._api()
        try:
            models = _authorized_models(api)
        finally:
            if own:
                api.close()
        report = []
        for model in models:
            local = self._pinned_fingerprint(model["id"], model["modelFingerprint"]) if self.has_handler(model["id"]) else None
            report.append(
                {
                    "id": model["id"],
                    "name": model["name"],
                    "handler": self.has_handler(model["id"]),
                    "published": model["currentVersionId"] is not None,
                    "fingerprint": local,
                    "fingerprintMatches": local is not None and local == model["modelFingerprint"],
                    "concurrency": model["concurrency"],
                }
            )
        return report

    def stop(self) -> None:
        """Finish the run in hand and stop leasing."""
        self._stop.set()

    def run(self) -> None:
        """Lease and run until stopped, `concurrency` runs at a time. A refused key stops every slot and is raised."""
        with closing(self._api()) as api:
            self._run(api, _authorized_models(api))

    def _run(self, api: WorkerApi, models: list[dict]) -> None:
        threads: list[threading.Thread] = []
        errors: list[BaseException] = []

        def slot() -> None:
            try:
                self._loop(api, False)
            except BaseException as error:  # noqa: BLE001 - handed to the caller's thread below
                errors.append(error)
                self._stop.set()

        try:
            self._start_check(api, models)
            threads = [threading.Thread(target=slot, name=f"oilab-slot-{n}", daemon=True) for n in range(self.concurrency)]
            for thread in threads:
                thread.start()
            while any(thread.is_alive() for thread in threads):
                for thread in threads:
                    thread.join(0.5)
            if errors:
                raise errors[0]
        except KeyboardInterrupt:
            self._stop.set()
            log.info("종료 신호 받음: 처리 중인 실행을 마친 뒤 종료")
            for thread in threads:
                thread.join()

    def once(self) -> str | None:
        """Wait for one run, run it and return its run ID."""
        api = self._api()
        try:
            self._start_check(api)
            return self._loop(api, True)
        finally:
            api.close()

    def _start_check(self, api: WorkerApi, models: list[dict] | None = None) -> None:
        if models is None:
            models = _authorized_models(api)
        missing = [model["id"] for model in models if not self.has_handler(model["id"])]
        if missing:
            raise WorkerConfigError(f"no handler for model(s): {', '.join(missing)}")
        for model in models:
            model_id = model["id"]
            rows, image = self.file_rows(model_id), self.image_digest()
            if not image and not rows:
                raise WorkerConfigError("set model_files or OILAB_IMAGE_DIGEST: the model needs a fingerprint")
            if model["concurrency"] is not None and self.concurrency > model["concurrency"]:
                log.warning("워커 노드 동시 처리 수가 모델 버전의 값보다 큼: 남는 자리는 쉼")

            # Registration is optional. Older servers do not have the report endpoint.
            # Never log a request body, response details or a local file path.
            try:
                api.report(model_id, self._build_report(model_id, rows, image))
            except ApiError as error:
                if error.status not in (403, 404):
                    log.warning("모델 %s 장비 정보 전송 실패(HTTP %s) · 실행 계속", model_id, error.status)
            except Exception:
                # Optional declarations can also fail during serialization, before HTTP starts.
                log.warning("모델 %s 장비 정보 전송 실패 · 실행 계속", model_id)

    def _loop(self, api: WorkerApi, once: bool) -> str | None:
        slot = _Slot(self._registry)
        try:
            while not self._stop.is_set():
                attempt = self._lease(api)
                if attempt is None:
                    continue
                self._process(api, slot, attempt)
                if once:
                    return attempt["runId"]
            return None
        finally:
            slot.stop()

    def _lease(self, api: WorkerApi) -> dict | None:
        # Same ID and secret on a lost response: the API gives back the same attempt and token.
        request_id = f"lease-{uuid.uuid4().hex}"
        secret = secrets.token_urlsafe(32)
        while not self._stop.is_set():
            try:
                return api.lease(request_id, secret, LEASE_WAIT_SECONDS)
            except ApiError as error:
                if error.status in (401, 403):
                    raise
                log.warning("받기 실패(%s): 잠시 뒤 다시 시도", error.code or error.status)
            except Exception as error:  # noqa: BLE001 - network trouble: keep the same lease request and try again
                log.warning("받기 연결 실패(%s): 잠시 뒤 다시 시도", type(error).__name__)
            self._stop.wait(5)
        return None

    def _process(self, api: WorkerApi, slot: _Slot, attempt: dict) -> None:
        log.info("실행 받음: run=%s 시도=%s", attempt["runId"], attempt["attemptNo"])
        work = Path(tempfile.mkdtemp(prefix="oilab-", dir=self._work_dir))
        (work / "in").mkdir()
        (work / "out").mkdir()
        lost = threading.Event()
        done = threading.Event()
        slot.cancelled.clear()
        refused: ApiError | None = None

        def extend() -> None:
            nonlocal refused
            refused = self._extend(api, attempt, slot, lost, done)
            if refused:
                self._stop.set()

        extender = threading.Thread(target=extend, name="oilab-extend", daemon=True)
        extender.start()
        try:
            self._run_attempt(api, slot, attempt, work, lost)
        except ApiError as error:
            if error.status in (401, 403):
                raise
            if error.code in _ABANDONED:
                log.warning("임대를 잃음: 이 실행의 보고는 버림(run=%s)", attempt["runId"])
            else:
                log.error("보고 실패(%s): 임대가 끝나면 다시 제안됨(run=%s)", error.code or error.status, attempt["runId"])
        except Exception as error:  # noqa: BLE001 - the run is retried by the platform after the lease ends
            log.error("처리 실패(%s): 임대가 끝나면 다시 제안됨(run=%s)", type(error).__name__, attempt["runId"])
        finally:
            done.set()
            extender.join()
            shutil.rmtree(work, ignore_errors=True)
        if refused:
            raise refused

    def _extend(self, api: WorkerApi, attempt: dict, slot: _Slot, lost: threading.Event, done: threading.Event) -> ApiError | None:
        interval = max(1.0, min(attempt["leaseSeconds"] / 3, 30.0))
        lease_end = _parse_time(attempt["leaseExpiresAt"])

        def stop() -> None:
            lost.set()
            slot.cancelled.set()

        while not done.wait(interval):
            try:
                answer = api.extend(attempt["id"], attempt["leaseToken"], slot.progress.value)
            except ApiError as error:
                if error.status in (401, 403):
                    stop()
                    return error
                if error.code == "RESEARCH_MODEL_LEASE_LOST":
                    stop()
                    return
                answer = None
            except Exception:  # noqa: BLE001 - one missed tick is fine, the lease outlasts three
                answer = None
            if answer is None:
                # Past the last lease the API grants, the report would be refused: stop computing.
                if time.time() >= lease_end:
                    log.warning("연장이 닿지 않은 채 임대가 끝남: 처리를 멈춤(run=%s)", attempt["runId"])
                    stop()
                    return
                continue
            if answer.get("cancelled"):
                stop()
                return
            lease_end = _parse_time(answer["leaseExpiresAt"])

    def _inputs(self, api: WorkerApi, attempt: dict, folder: Path) -> dict[str, InputFile]:
        values = attempt["input"]
        refs = {name: file_ref(value) for name, value in values.items()}
        refs = {name: ref for name, ref in refs.items() if ref is not None}
        files: dict[str, InputFile] = {}
        listed = (
            {row["item"]: row for row in api.inputs(attempt["id"], attempt["leaseToken"])}
            if any("fileId" in ref for ref in refs.values())
            else {}
        )
        for name, ref in refs.items():
            if "fileId" in ref:
                row = listed.get(name)
                if row is None or row["fileId"] != ref["fileId"]:
                    raise HandlerError("input-unreadable", "input file not offered")
                target = folder / name
                target.mkdir()
                plain = Path(row["name"]).name
                path = target / (plain if plain not in ("", ".", "..") else "input")
                api.download(row["url"], path)
                file = InputFile(path, row["sha256"], row["mediaType"], row["name"], row["scanned"])
            else:
                local = self.local_inputs.get(ref["institutionRef"])
                if local is None:
                    raise HandlerError("input-unreadable", "institution input not registered in local_inputs")
                path = (self.base_dir / local).resolve()
                media = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                file = InputFile(path, ref["sha256"], media, path.name, None)
            try:
                same = file.path.is_file() and fp.file_sha256(file.path) == ref["sha256"]
            except OSError as error:
                raise HandlerError("input-unreadable", "input file cannot be read") from error
            if not same:
                raise HandlerError("input-unreadable", "input file SHA-256 differs")
            files[name] = file
        return files

    def _run_attempt(self, api: WorkerApi, slot: _Slot, attempt: dict, work: Path, lost: threading.Event) -> None:
        values = attempt["input"]
        # The digest of what arrived, not the pinned one: the API compares the two.
        input_sha = canonical_sha256(values)
        if input_sha != attempt["inputSha256"]:
            log.warning("받은 입력의 지문이 요청 때와 다름: 실행은 실패로 끝남")
        model_fingerprint = self._pinned_fingerprint(attempt["modelId"], attempt["modelFingerprint"])
        if model_fingerprint != attempt["modelFingerprint"]:
            log.warning("모델 지문이 게시된 실행 버전과 다름: 실행은 FINGERPRINT_MISMATCH로 끝남")
        try:
            files = self._inputs(api, attempt, work / "in")
        except HandlerError as error:
            self._fail(api, attempt, error.code, None)
            return
        if slot.cancelled.is_set():
            log.warning("실행 중단(취소·임대 잃음): 처리 전에 멈춤(run=%s)", attempt["runId"])
            return
        job = {
            "runId": attempt["runId"],
            "attemptNo": attempt["attemptNo"],
            "purpose": attempt["purpose"],
            "modelId": attempt["modelId"],
            "outputDir": str(work / "out"),
            "inputs": handler_inputs(values, files),
            "deadline": _parse_time(attempt["runDeadlineAt"]),
        }
        deadline = job["deadline"]
        # Already past the deadline (a slow download): a warm handler would answer before any stop notice.
        if time.time() >= deadline:
            log.warning("실행 중단(취소·기한·임대 잃음): 보고하지 않음(run=%s)", attempt["runId"])
            return
        answer = slot.execute(job, deadline)
        # A stop notice (cancel, run deadline, lost lease) voids the run even if the handler still answered: the API
        # refuses reports past the deadline, so neither files nor a result are sent.
        if lost.is_set() or slot.cancelled.is_set() or answer["kind"] in ("cancelled", "stopped"):
            log.warning("실행 중단(취소·기한·임대 잃음): 보고하지 않음(run=%s)", attempt["runId"])
            return
        if answer["kind"] == "error":
            self._fail(api, attempt, answer["code"], answer.get("summary"))
            return
        try:
            output = self._upload_outputs(api, attempt, answer["outputs"], work / "out")
        except HandlerError as error:
            self._fail(api, attempt, error.code, None)
            return
        body = {
            "leaseToken": attempt["leaseToken"],
            "output": output,
            "modelFingerprint": model_fingerprint,
            "inputSha256": input_sha,
            "sdkVersion": __version__,
            "environment": {"python": platform.python_version()},
        }
        api.complete(attempt["id"], body)
        log.info("완료 보고: run=%s", attempt["runId"])

    def _upload_outputs(self, api: WorkerApi, attempt: dict, outputs: dict, out_dir: Path) -> dict:
        root = out_dir.resolve()
        values: dict[str, Any] = {}
        for name, value in outputs.items():
            if isinstance(value, dict) and "__oilab_path__" in value:
                path = Path(value["__oilab_path__"])
                if path.is_symlink() or not path.resolve().is_relative_to(root) or not path.is_file():
                    raise HandlerError("model-error", "output files must be regular files from ctx.output_path")
                values[name] = self._upload(api, attempt, name, path, value.get("mediaType"))
            else:
                _check_json(value)
                values[name] = value
        return values

    def _upload(self, api: WorkerApi, attempt: dict, item: str, path: Path, media_type: str | None) -> dict:
        size = path.stat().st_size
        if size == 0:
            raise HandlerError("model-error", "output files cannot be empty")
        sha = fp.file_sha256(path)
        media = media_type or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        body = {
            "leaseToken": attempt["leaseToken"],
            "item": item,
            "name": path.name,
            "size": size,
            "sha256": sha,
            "mediaType": media,
        }
        try:
            started = api.file(attempt["id"], body)
        except ApiError as error:
            # The item's type or size is refused: the next attempt would make the same file, so fail the run now.
            if 400 <= error.status < 500 and error.status not in (401, 403, 409):
                log.error("결과 파일 거부(%s): 실행을 실패로 보고", error.code or error.status)
                raise HandlerError("model-error", "output file refused by the API") from error
            raise
        upload = started["upload"]
        api.upload(upload["url"], upload["headers"], path)
        return {"fileId": started["file"]["id"], "sha256": sha}

    def _fail(self, api: WorkerApi, attempt: dict, code: str, summary: str | None) -> None:
        body: dict[str, Any] = {"leaseToken": attempt["leaseToken"], "code": code}
        if summary:
            body["summary"] = summary
        api.fail(attempt["id"], body)
        log.info("실패 보고: run=%s 코드=%s", attempt["runId"], code)


def _finite(value: Any) -> bool:
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, dict):
        return all(_finite(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return all(_finite(item) for item in value)
    return True


def _check_json(value: Any) -> None:
    if not _finite(value):
        raise HandlerError("model-error", "outputs cannot hold NaN or infinity")
    try:
        canonical_json(value)
    except TypeError as error:
        raise HandlerError("model-error", "outputs must be JSON values or ctx.output_path files") from error
