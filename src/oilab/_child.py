"""The handler's own process. The parent keeps the lease alive and can end this process when a run must stop.

One child per concurrency slot: `@worker.setup` runs once when the child starts (load the model there), then jobs
arrive one at a time over a pipe. A traceback goes to this process's stderr, which is the institution's log.
"""

from __future__ import annotations

import inspect
import json
import os
import subprocess
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path, PurePath
from typing import Any, Callable

from .values import Cancelled, HandlerError, InputFile, Table

# The last variable is only discarded, never used for authentication.
KEY_ENV = ("OILAB_SERVICE_KEY", "OILAB_SERVICE_KEY_FILE", "OILAB_WORKER_KEY")


def take_credentials() -> tuple[str | None, str | None]:
    value, path, _ = (os.environ.pop(name, None) for name in KEY_ENV)
    return value, path


@dataclass
class Registry:
    """What the child needs: picklable, so handlers must be module-level functions."""

    handlers: dict[str | None, Callable[..., dict]] = field(default_factory=dict)
    commands: dict[str | None, list[str]] = field(default_factory=dict)
    setup: Callable[[], Any] | None = None
    base_dir: str = "."

    def target(self, model_id: str) -> Callable[..., dict] | list[str] | None:
        for key in (model_id, None):
            if key in self.handlers:
                return self.handlers[key]
            if key in self.commands:
                return self.commands[key]
        return None


class Context:
    """The handler's view of the run: progress, cancellation and where to write output files."""

    def __init__(self, job: dict, progress: Any, cancelled: Any):
        self.run_id: str = job["runId"]
        self.attempt_no: int = job["attemptNo"]
        self.purpose: str = job["purpose"]
        self.model_id: str = job["modelId"]
        self.output_dir = Path(job["outputDir"])
        self.media_types: dict[str, str] = {}
        self._progress = progress
        self._cancelled = cancelled

    def progress(self, value: float) -> None:
        """0 to 1; sent with the next lease extension."""
        self._progress.value = min(1.0, max(0.0, float(value)))

    @property
    def cancelled(self) -> bool:
        return self._cancelled.is_set()

    def raise_if_cancelled(self) -> None:
        if self._cancelled.is_set():
            raise Cancelled()

    def output_path(self, item: str, suffix: str = "", media_type: str | None = None) -> Path:
        """A path for the output item's file. Return it as that item's value; other paths are refused.

        `media_type` names the file's type when the suffix does not (otherwise it is guessed from the suffix).
        """
        if not item or "/" in item or "\\" in item or item.startswith(".") or "/" in suffix or "\\" in suffix:
            raise ValueError("output item names and suffixes cannot contain path separators")
        path = self.output_dir / f"{item}{suffix}"
        if media_type:
            self.media_types[str(path)] = media_type
        return path


def _call(handler: Callable[..., dict], inputs: dict, ctx: Context, state: Any) -> dict:
    params = [
        p
        for p in inspect.signature(handler).parameters.values()
        if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
    ]
    return handler(inputs, ctx, state) if len(params) >= 3 else handler(inputs, ctx)


def _json_input(value: Any) -> Any:
    if isinstance(value, InputFile):
        return {"path": str(value.path), "sha256": value.sha256, "mediaType": value.media_type, "name": value.name}
    if isinstance(value, Table):
        return value.rows
    return value


def run_command(argv: list[str], inputs: dict, ctx: Context, base_dir: str) -> dict:
    """A model outside Python: input.json in, output.json out, exit code 0 for success.

    A file output is written as {"file": "<name inside OILAB_OUTPUT_DIR>"}, with "mediaType" when the name does not
    tell it.
    """
    work = ctx.output_dir.parent
    input_json = work / "input.json"
    output_json = work / "output.json"
    input_json.write_text(json.dumps({k: _json_input(v) for k, v in inputs.items()}), encoding="utf-8")
    env = {
        **{name: value for name, value in os.environ.items() if name not in KEY_ENV},
        "OILAB_INPUT_JSON": str(input_json),
        "OILAB_OUTPUT_JSON": str(output_json),
        "OILAB_OUTPUT_DIR": str(ctx.output_dir),
    }
    # Same process group as this handler process: when the worker ends the handler, the program ends with it.
    process = subprocess.Popen(argv, cwd=base_dir, env=env)
    while process.poll() is None:
        if ctx.cancelled:
            process.terminate()
            process.wait()
            raise Cancelled()
        time.sleep(0.2)
    if process.returncode != 0:
        raise HandlerError("model-error", f"command exited with {process.returncode}")
    try:
        values = json.loads(output_json.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise HandlerError("model-error", "command wrote no readable output.json") from error
    if not isinstance(values, dict):
        raise HandlerError("model-error", "output.json is not an object")
    out: dict[str, Any] = {}
    for name, value in values.items():
        if isinstance(value, dict) and "file" in value and set(value) <= {"file", "mediaType"}:
            path = ctx.output_dir / str(value["file"])
            if isinstance(value.get("mediaType"), str):
                ctx.media_types[str(path)] = value["mediaType"]
            out[name] = path
        else:
            out[name] = value
    return out


def _sent(value: Any, ctx: Context) -> Any:
    # Paths cross the pipe as text with a marker so the parent can tell files from text values.
    if not isinstance(value, PurePath):
        return value
    marker = {"__oilab_path__": str(value)}
    if str(value) in ctx.media_types:
        marker["mediaType"] = ctx.media_types[str(value)]
    return marker


def child_main(conn: Any, progress: Any, cancelled: Any) -> None:
    # A process group of its own, so that ending the handler also ends any program it started.
    if hasattr(os, "setsid"):
        os.setsid()
    registry: Registry = conn.recv()
    os.chdir(registry.base_dir)
    # Importing the handler module again here (spawn) may load a .env file that holds the key: drop it before setup
    # and again before every job, since setup or a handler may load it too.
    take_credentials()
    try:
        state = registry.setup() if registry.setup else None
    except BaseException:  # noqa: BLE001 - every setup failure fails the jobs, the traceback stays local
        traceback.print_exc()
        while (job := conn.recv()) is not None:
            conn.send({"kind": "error", "code": "model-error", "summary": None})
        return
    while (job := conn.recv()) is not None:
        take_credentials()
        progress.value = 0.0
        # A job may wait here while setup loads the model; if its deadline or a stop notice came meanwhile, the
        # handler must not start at all.
        if cancelled.is_set() or time.time() >= job["deadline"]:
            conn.send({"kind": "cancelled"})
            continue
        ctx = Context(job, progress, cancelled)
        target = registry.target(job["modelId"])
        try:
            if target is None:
                raise HandlerError("unsupported-input", "no handler for this model")
            if isinstance(target, list):
                outputs = run_command(target, job["inputs"], ctx, registry.base_dir)
            else:
                outputs = _call(target, job["inputs"], ctx, state)
            if not isinstance(outputs, dict):
                raise HandlerError("model-error", "handler did not return a dict")
            conn.send({"kind": "ok", "outputs": {k: _sent(v, ctx) for k, v in outputs.items()}})
        except Cancelled:
            conn.send({"kind": "cancelled"})
        except HandlerError as error:
            traceback.print_exc()
            conn.send({"kind": "error", "code": error.code, "summary": error.summary})
        except BaseException:  # noqa: BLE001 - any other failure is model-error, details stay local
            traceback.print_exc()
            conn.send({"kind": "error", "code": "model-error", "summary": None})
