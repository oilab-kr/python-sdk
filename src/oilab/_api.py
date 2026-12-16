"""The worker side of the OILAB relay API (`/v1/research-model-runs/lease`, `/v1/research-model-attempts/{id}/…`).

Bodies match the API's strict schemas field for field: an extra field is a 400. Errors carry `code`, `details` and
`requestId` only (no message), so callers branch on the code.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from ._version import __version__

_MAX_SAFE = 2**53
_CHUNK = 1 << 20
# httpx writes every request URL at INFO, and a presigned storage URL is a short-lived key to the file (with its name).
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)

# Plain HTTP only to this machine (local tests). The key, the inputs and the presigned URLs cross the network otherwise.
_LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")


def require_https(url: str) -> None:
    parsed = httpx.URL(url)
    if parsed.scheme == "https" or (parsed.scheme == "http" and parsed.host in _LOCAL_HOSTS):
        return
    raise ValueError("the API and the file storage are reached over HTTPS (plain HTTP only to localhost)")


def _js_int(text: str) -> int | float:
    # The API is JavaScript: integers past 2^53 are doubles there, so read them the same way.
    value = int(text)
    return value if -_MAX_SAFE <= value <= _MAX_SAFE else float(text)


def loads(text: str) -> Any:
    return json.loads(text, parse_int=_js_int)


class ApiError(Exception):
    def __init__(self, status: int, code: str | None, details: Any = None):
        super().__init__(f"HTTP {status} {code or ''}".strip())
        self.status = status
        self.code = code
        self.details = details


class WorkerApi:
    """One service key. Retries transport errors and 5xx for calls that are safe to repeat with the same body."""

    def __init__(
        self,
        base_url: str,
        key: str,
        *,
        verify: bool | str = True,
        transport: httpx.BaseTransport | None = None,
        storage_transport: httpx.BaseTransport | None = None,
        retries: int = 5,
        backoff: float = 1.0,
    ):
        require_https(base_url)
        headers = {"authorization": f"Bearer {key}", "user-agent": f"oilab-python/{__version__}"}
        timeout = httpx.Timeout(30.0, read=60.0)
        # trust_env (the default) keeps HTTPS_PROXY and SSL_CERT_FILE working on institution networks.
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"), headers=headers, timeout=timeout, verify=verify, transport=transport
        )
        # Presigned storage URLs carry their own authority; the service key never goes there.
        self._storage = httpx.Client(
            timeout=httpx.Timeout(30.0, read=300.0, write=300.0), verify=verify, transport=storage_transport
        )
        self._retries = retries
        self._backoff = backoff

    def close(self) -> None:
        self._client.close()
        self._storage.close()

    def _send(self, method: str, path: str, body: Any, retry: bool) -> httpx.Response:
        attempt = 0
        while True:
            try:
                response = self._client.request(method, f"/v1{path}", json=body)
            except httpx.TransportError:
                if not retry or attempt >= self._retries:
                    raise
            else:
                if response.status_code < 500 or not retry or attempt >= self._retries:
                    return response
            time.sleep(self._backoff * (2**attempt))
            attempt += 1

    def _call(self, method: str, path: str, body: Any = None, *, retry: bool = True) -> Any:
        response = self._send(method, path, body, retry)
        if response.status_code == 204:
            return None
        if response.is_success:
            return loads(response.text)
        try:
            error = loads(response.text)
        except ValueError:
            error = {}
        if not isinstance(error, dict):
            error = {}
        raise ApiError(response.status_code, error.get("code"), error.get("details"))

    def whoami(self) -> dict:
        return self._call("GET", "/research-model-workers/me")

    def report(self, model_id: str, body: dict) -> dict:
        return self._call("PUT", f"/research-model-workers/me/models/{quote(model_id, safe='')}/report", body)

    def lease(self, request_id: str, secret: str, wait_seconds: int) -> dict | None:
        body = {
            "leaseRequestId": request_id,
            "leaseSecret": secret,
            "waitSeconds": wait_seconds,
            "agentVersion": __version__,
        }
        result = self._call("POST", "/research-model-runs/lease", body)
        return None if result is None else result["attempt"]

    def inputs(self, attempt_id: str, token: str) -> list[dict]:
        return self._call("POST", f"/research-model-attempts/{attempt_id}/inputs", {"leaseToken": token})["files"]

    def extend(self, attempt_id: str, token: str, progress: float | None) -> dict:
        body: dict[str, Any] = {"leaseToken": token}
        if progress is not None:
            body["progress"] = min(1.0, max(0.0, progress))
        # One try: the next tick sends again, and a lease outlasts three ticks.
        return self._call("POST", f"/research-model-attempts/{attempt_id}/extend", body, retry=False)

    def file(self, attempt_id: str, body: dict) -> dict:
        # Not repeated: a second call would open a second upload for the same item.
        return self._call("POST", f"/research-model-attempts/{attempt_id}/files", body, retry=False)

    def complete(self, attempt_id: str, body: dict) -> dict:
        return self._call("POST", f"/research-model-attempts/{attempt_id}/complete", body)

    def fail(self, attempt_id: str, body: dict) -> dict:
        return self._call("POST", f"/research-model-attempts/{attempt_id}/fail", body)

    def download(self, url: str, destination: Path) -> None:
        require_https(url)
        with self._storage.stream("GET", url) as response:
            response.raise_for_status()
            with destination.open("wb") as handle:
                for chunk in response.iter_bytes(_CHUNK):
                    handle.write(chunk)

    def upload(self, url: str, headers: dict[str, str], source: Path) -> None:
        """One PUT, read from disk in pieces. The length is set so the body is not sent chunked (presigned PUTs need it)."""
        require_https(url)
        size = source.stat().st_size
        sent = {name: value for name, value in headers.items() if name.lower() != "content-length"}
        sent["content-length"] = str(size)
        response = self._storage.put(url, content=_chunks(source), headers=sent)
        response.raise_for_status()


def _chunks(source: Path) -> Iterator[bytes]:
    with source.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            yield chunk
