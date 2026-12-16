"""Private entry point for systemd and the Windows Service Control Manager."""

from __future__ import annotations

import logging
import os
import signal
import sys
from contextlib import closing
from pathlib import Path

from ._api import ApiError
from ._child import take_credentials
from ._service import CREDENTIAL, open_api, redact, service_models
from .cli import _load
from .worker import Worker, WorkerConfigError

CONFIG_ERROR = 78


class Formatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


class Daemon:
    """A stop during startup must survive the import of the handler module."""

    worker: Worker | None = None
    stopping = False

    def stop(self, *_: object) -> None:
        if self.stopping:
            return
        self.stopping = True
        if self.worker is not None:
            self.worker.stop()

    def run(self, app: str, key: Path, *, systemd_credential: bool = False) -> int:
        take_credentials()
        try:
            with closing(open_api(key, systemd_credential=systemd_credential)) as api:
                models = service_models(api)
                try:
                    self.worker = _load(app)
                except (ImportError, SyntaxError):
                    raise WorkerConfigError(f"{app} 로드 실패. 모듈 이름과 설치한 패키지 확인 필요") from None
                take_credentials()
                if not self.stopping:
                    logging.info("OILAB 워커 노드 시작")
                    self.worker._run(api, models)
                logging.info("OILAB 워커 노드 종료")
                return 0
        except WorkerConfigError as error:
            logging.error("설정 오류: %s", error)
            return CONFIG_ERROR
        except ApiError as error:
            logging.error("OILAB API 요청 실패 (HTTP %d)", error.status)
            return CONFIG_ERROR if error.status in (401, 403) else 1
        except Exception as error:
            logging.error("워커 노드 실행 실패 (%s)", type(error).__name__)
            return 1


def main() -> int:
    if sys.platform == "win32":
        from ._windows import dispatch

        dispatch(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
        return 0
    daemon = Daemon()
    signal.signal(signal.SIGTERM, daemon.stop)
    signal.signal(signal.SIGINT, daemon.stop)
    handler = logging.StreamHandler()
    handler.setFormatter(Formatter("%(levelname)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    directory = os.environ.pop("CREDENTIALS_DIRECTORY", None)
    if not directory or not Path(directory).is_absolute():
        logging.error("서비스 키 파일 경로 없음 · systemd 서비스의 LoadCredential 설정 확인 필요")
        return CONFIG_ERROR
    return daemon.run(sys.argv[1], Path(directory) / CREDENTIAL, systemd_credential=True)


if __name__ == "__main__":
    sys.exit(main())
