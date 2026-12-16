"""An in-memory stand-in for the worker side of the OILAB API and the file storage.

Request bodies are checked the way the API's strict schemas check them: an extra or malformed field fails
the test the way the real API answers 400.
"""

from __future__ import annotations

import json
import re
import time

import httpx

HEX64 = re.compile(r"^[0-9a-f]{64}$")
CODES = {"input-unreadable", "model-error", "resource-exhausted", "unsupported-input"}


def _strict(body: dict, required: set[str], optional: set[str] = frozenset()) -> None:
    keys = set(body)
    assert required <= keys, f"missing {required - keys}"
    assert keys <= required | optional, f"unknown {keys - required - optional}"


def check_lease(body: dict) -> None:
    _strict(body, {"leaseRequestId", "leaseSecret"}, {"waitSeconds", "agentVersion"})
    assert re.fullmatch(r"[A-Za-z0-9._:-]{8,100}", body["leaseRequestId"])
    assert 32 <= len(body["leaseSecret"]) <= 200
    assert 0 <= body.get("waitSeconds", 0) <= 25
    assert len(body.get("agentVersion", "")) <= 40


def check_complete(body: dict) -> None:
    _strict(
        body,
        {"leaseToken", "output", "modelFingerprint", "inputSha256"},
        {"workerVersion", "sdkVersion", "environment"},
    )
    assert HEX64.match(body["modelFingerprint"]) and HEX64.match(body["inputSha256"])
    assert isinstance(body["output"], dict)
    assert len(body.get("sdkVersion", "")) <= 40
    for key, value in body.get("environment", {}).items():
        assert len(key) <= 60 and isinstance(value, str) and len(value) <= 200


def check_fail(body: dict) -> None:
    _strict(body, {"leaseToken", "code"}, {"summary"})
    assert body["code"] in CODES
    assert len(body.get("summary", "")) <= 500


def check_file(body: dict) -> None:
    _strict(body, {"leaseToken", "item", "name", "size", "sha256", "mediaType"})
    assert body["size"] >= 1 and HEX64.match(body["sha256"])


class FakeApi:
    def __init__(self, *, models: list[dict], attempts: list[dict], files: dict | None = None):
        self.models = models
        self.queue = list(attempts)
        # item → {"name", "mediaType", "content", "scanned"} for input files offered to the attempt.
        self.files = files or {}
        self.calls: list[tuple[str, dict | None]] = []
        self.uploads: dict[str, bytes] = {}
        self.extend_answer: dict | None = None
        self.complete_error: tuple[int, str] | None = None
        self.lease_failures = 0
        self.lease_error: tuple[int, str] | None = None
        self.file_error: tuple[int, str] | None = None
        self.extend_fails = False
        self.complete_drops = 0
        # Signed storage URLs carry their authority and the download name in the query, as S3 presigned URLs do.
        self.signature = "X-Amz-Signature=sig-0123secret&response-content-disposition=attachment%3B%20filename%3D"
        self.download_delay = 0.0
        self.headers_seen: list[dict] = []
        self.key = "service-key"

    def bodies(self, kind: str) -> list[dict]:
        return [body for name, body in self.calls if name == kind]

    def _json(self, status: int, body: dict | None = None) -> httpx.Response:
        return httpx.Response(status, json=body) if body is not None else httpx.Response(status)

    def api(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == f"Bearer {self.key}"
        path = request.url.path
        body = json.loads(request.content) if request.content else None
        if path == "/v1/research-model-workers/me":
            self.calls.append(("whoami", None))
            return self._json(200, {"worker": {"id": "w1"}, "models": self.models})
        if re.fullmatch(r"/v1/research-model-workers/me/models/[^/]+/report", path):
            assert request.method == "PUT"
            self.calls.append(("model-report", body))
            return self._json(200, {"workerId": "w1", "report": body})
        if path == "/v1/research-model-runs/lease":
            check_lease(body)
            self.calls.append(("lease", body))
            if self.lease_failures:
                self.lease_failures -= 1
                raise httpx.ConnectError("connection reset")
            if self.lease_error:
                status, code = self.lease_error
                return self._json(status, {"code": code, "details": {}, "requestId": "r1"})
            if not self.queue:
                return self._json(204)
            return self._json(200, {"attempt": self.queue.pop(0)})
        match = re.fullmatch(r"/v1/research-model-attempts/([^/]+)/(\w+)", path)
        assert match, path
        action = match.group(2)
        self.calls.append((action, body))
        if action == "inputs":
            _strict(body, {"leaseToken"})
            rows = [
                {
                    "item": item,
                    "ordinal": 0,
                    "fileId": f"file-{item}",
                    "sha256": spec["sha256"],
                    "size": len(spec["content"]),
                    "mediaType": spec["mediaType"],
                    "name": spec["name"],
                    "scanned": spec.get("scanned", True),
                    "url": f"https://storage.test/in/{item}?{self.signature}{spec['name']}",
                    "expiresIn": 60,
                }
                for item, spec in self.files.items()
            ]
            return self._json(200, {"files": rows})
        if action == "extend":
            _strict(body, {"leaseToken"}, {"progress"})
            if self.extend_fails:
                raise httpx.ConnectError("no route")
            return self._json(
                200,
                self.extend_answer
                or {"leaseExpiresAt": "2099-01-01T00:00:00Z", "runDeadlineAt": "2099-01-01T00:00:00Z", "cancelled": False},
            )
        if action == "files":
            check_file(body)
            if self.file_error:
                status, code = self.file_error
                return self._json(status, {"code": code, "details": {}, "requestId": "r1"})
            file_id = f"out-{body['item']}"
            return self._json(
                200,
                {
                    "file": {"id": file_id},
                    "upload": {
                        "method": "PUT",
                        "url": f"https://storage.test/out/{file_id}?{self.signature}{body['name']}",
                        "headers": {"content-type": body["mediaType"], "x-amz-checksum-sha256": "given"},
                        "expiresAt": "2099-01-01T00:00:00Z",
                    },
                },
            )
        if action in ("complete", "fail"):
            (check_complete if action == "complete" else check_fail)(body)
            if action == "complete" and self.complete_drops:
                # The API wrote the report but the answer never arrived.
                self.complete_drops -= 1
                raise httpx.ReadTimeout("answer lost")
            if action == "complete" and self.complete_error:
                status, code = self.complete_error
                return self._json(status, {"code": code, "details": {}, "requestId": "r1"})
            return self._json(200, {"attemptId": match.group(1), "runId": "run", "state": "reported"})
        raise AssertionError(path)

    def storage(self, request: httpx.Request) -> httpx.Response:
        assert "authorization" not in request.headers, "the service key must not reach the storage"
        path = request.url.path
        if request.method == "GET" and path.startswith("/in/"):
            time.sleep(self.download_delay)
            return httpx.Response(200, content=self.files[path[4:]]["content"])
        if request.method == "PUT" and path.startswith("/out/"):
            assert request.headers["x-amz-checksum-sha256"] == "given"
            self.headers_seen.append(dict(request.headers))
            self.uploads[path[5:]] = request.read()
            return httpx.Response(200)
        raise AssertionError(path)
