"""`oilab-worker`: run a handler module as an OILAB worker.

    oilab-worker run app:worker          keep leasing runs
    oilab-worker once app:worker         wait for one run, run it, exit
    oilab-worker test app:worker         key, models, handlers and fingerprints
    oilab-worker service --help          manage a resident worker
    oilab-worker fingerprint app:worker  model file rows for the spec and the fingerprint (--model <ID> for one model)

Exit code 1 always ends stderr with one fixed line, so a person or a script can tell the cause from the last line.
"""

from __future__ import annotations

import argparse
import importlib
import json
import logging
import os
import signal
import sys
import traceback

import httpx

from . import _service, fingerprint as fp
from ._api import ApiError
from ._version import __version__
from .worker import KeyConfigError, Worker, WorkerConfigError


def _load(reference: str) -> Worker:
    module_name, _, attribute = reference.partition(":")
    sys.path.insert(0, os.getcwd())
    worker = getattr(importlib.import_module(module_name), attribute or "worker", None)
    if not isinstance(worker, Worker):
        raise WorkerConfigError(f"{reference} is not a Worker")
    return worker


def _interrupt(_signum: int, _frame: object) -> None:
    raise KeyboardInterrupt


def _test(worker: Worker) -> int:
    report = worker.check()
    ok = bool(report)
    for model in report:
        problems = []
        if not model["handler"]:
            problems.append("핸들러 없음")
        if not model["published"]:
            problems.append("게시된 실행 버전 없음")
        elif not model["fingerprintMatches"]:
            problems.append("모델 지문 다름")
        ok = ok and not problems
        print(f"{model['id']}  {'정상' if not problems else ', '.join(problems)}")
    if not report:
        print("이 키로 받을 모델 없음")
        print("점검 실패: 이 키로 받을 모델 없음", file=sys.stderr)
    elif not ok:
        failed = sum(1 for model in report if not (model["handler"] and model["published"] and model["fingerprintMatches"]))
        print(f"점검 실패: 문제가 있는 모델 {failed}개", file=sys.stderr)
    return 0 if ok else 1


def _fingerprint(worker: Worker, model_id: str | None) -> int:
    # Each file is read once: the printed rows and the fingerprint come from the same reading.
    image = worker.image_digest()
    rows = worker.file_rows(model_id)
    print(
        json.dumps(
            {
                "fingerprint": fp.model_fingerprint(image, rows),
                "weightFingerprints": {"image": image, "files": rows},
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="oilab-worker")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    commands = {name: sub.add_parser(name) for name in ("run", "once", "test", "fingerprint")}
    for command in commands.values():
        command.add_argument("app", nargs="?", default="app:worker", help="module:attribute")
    commands["fingerprint"].add_argument("--model", help="model ID whose own model_files to use")
    _service.add_parser(sub)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    previous = {sig: signal.getsignal(sig) for sig in (signal.SIGTERM, signal.SIGINT)}
    signal.signal(signal.SIGTERM, _interrupt)
    try:
        if args.command == "service":
            return _service.manage(args)
        worker = _load(args.app)
        if args.command == "run":
            # Raising in Thread.join can lose track of a live slot. Let the worker drain it.
            def stop(*_: object) -> None:
                worker.stop()

            signal.signal(signal.SIGTERM, stop)
            signal.signal(signal.SIGINT, stop)
            worker.run()
            return 0
        if args.command == "once":
            run_id = worker.once()
            print(run_id or "")
            return 0
        if args.command == "test":
            return _test(worker)
        return _fingerprint(worker, args.model)
    except KeyConfigError as error:
        print(f"설정 오류 [{error.code}] {error}", file=sys.stderr)
        return 1
    except WorkerConfigError as error:
        print(f"설정 오류: {error}", file=sys.stderr)
        return 1
    except ApiError as error:
        if error.status == 401:
            print("키 인증 실패: 키가 삭제되었거나 만료됨. 운영자에게 키 재발급 요청 필요", file=sys.stderr)
        elif error.status == 403:
            print("처리할 수 있는 모델 없음 · 서비스 키 권한 확인 [403 FORBIDDEN]", file=sys.stderr)
        else:
            print(f"API 오류: {error.status} {error.code or ''}".rstrip(), file=sys.stderr)
        return 1
    except httpx.TransportError as error:
        print(f"연결 실패: {type(error).__name__}. API 주소, 방화벽, 프록시, 사설 CA 확인 필요", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        # For run a stop signal is the normal way to stop, also before the first lease.
        return 0 if args.command == "run" else 130
    except Exception as error:  # noqa: BLE001 - keep the traceback, then the fixed last line
        traceback.print_exc()
        print(f"오류: {type(error).__name__}", file=sys.stderr)
        return 1
    finally:
        for sig, handler in previous.items():
            if handler is not None:
                signal.signal(sig, handler)


if __name__ == "__main__":
    sys.exit(main())
