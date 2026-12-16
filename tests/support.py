"""Helpers for testing a model without a server: load the model folder's worker and serve one run on the fake API.

Copy this file and `fake_api.py` into your project's `tests/` folder and point MODELS at the folder that holds your
model folders (the folders `oilab-worker` is run in). Chapter 9 of the developer guide quotes this file.
"""

import hashlib
import importlib
import sys
from pathlib import Path

import httpx

from fake_api import FakeApi
from oilab import Worker
from oilab._api import WorkerApi
from oilab.canonical import canonical_sha256

MODELS = Path(__file__).resolve().parent.parent / "examples"
PNG = "image/png"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_worker(monkeypatch, folder: str, module: str) -> Worker:
    """Import the model's own module from its own folder, the way `oilab-worker run <module>:worker` does."""
    monkeypatch.chdir(MODELS / folder)
    monkeypatch.syspath_prepend(str(MODELS / folder))
    for name in ("app", "command_app"):  # forget a module of the same name loaded by an earlier test
        sys.modules.pop(name, None)
    return importlib.import_module(module).worker


def run_once(worker: Worker, values: dict, files: dict[str, tuple[Path, str]], fingerprint: str | None = None) -> FakeApi:
    """Serve one run with these input values; `files` maps an input item to (path, media type)."""
    served = {
        item: {"name": path.name, "mediaType": media, "content": path.read_bytes(), "sha256": sha(path)}
        for item, (path, media) in files.items()
    }
    fingerprint = fingerprint or worker.fingerprint()
    attempt = {
        "id": "att-1",
        "attemptNo": 1,
        "runId": "run-1",
        "modelId": "model-1",
        "versionId": "ver-1",
        "purpose": "try",
        "input": values,
        "inputSha256": canonical_sha256(values),
        "modelFingerprint": fingerprint,
        "leaseToken": "t" * 43,
        "leaseSeconds": 60,
        "leaseExpiresAt": "2099-01-01T00:00:00Z",
        "runDeadlineAt": "2099-01-01T00:00:00Z",
    }
    model = {
        "id": "model-1",
        "name": "m",
        "status": "published",
        "currentVersionId": "ver-1",
        "concurrency": 1,
        "modelFingerprint": fingerprint,
    }
    fake = FakeApi(models=[model], attempts=[attempt], files=served)
    worker._api = lambda: WorkerApi(  # noqa: SLF001 - tests swap the network for the fake API
        "https://api.test",
        fake.key,
        transport=httpx.MockTransport(fake.api),
        storage_transport=httpx.MockTransport(fake.storage),
        retries=2,
        backoff=0,
    )
    assert worker.once() == "run-1"
    return fake
