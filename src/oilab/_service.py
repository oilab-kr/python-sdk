"""Install and inspect a single resident worker per service manager."""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from contextlib import closing
from pathlib import Path

from ._api import ApiError, WorkerApi
from ._child import take_credentials
from .worker import KeyConfigError, WorkerConfigError, _check_sources, _file_key

UNIT = "oilab-worker.service"
CREDENTIAL = "service-key.json"
WINDOWS = sys.platform == "win32"


def add_parser(sub) -> None:
    actions = sub.add_parser("service", help="상시 워커 노드 서비스 관리").add_subparsers(dest="action", required=True)
    descriptions = {
        "install": "서비스 키 권한 확인 후 서비스 등록과 시작",
        "uninstall": "서비스 중지와 등록 해제 (키 파일 유지)",
        "status": "서비스 상태 확인",
        "logs": "최근 로그 100줄 확인",
    }
    if WINDOWS:
        descriptions["protect"] = "서비스 키 파일을 관리자와 서비스 계정만 읽도록 설정"
    for action, description in descriptions.items():
        cmd = actions.add_parser(action, help=description, description=description)
        if not WINDOWS:
            cmd.add_argument("--system", action="store_true", help="Linux 시스템 서비스 관리 (기본값은 사용자 서비스)")
        if action in ("install", "protect"):
            cmd.add_argument("--key-file", help="서비스 키 JSON 파일 경로 (기본값은 OILAB_SERVICE_KEY_FILE)")
        if action == "install":
            cmd.add_argument("app", nargs="?", default="app:worker", help="module:attribute")
            if WINDOWS:
                cmd.add_argument("--no-start", action="store_true", help="서비스 등록 후 첫 시작 보류 (부팅 시 자동 시작)")
            else:
                cmd.add_argument("--run-as", help="시스템 서비스 실행 계정")


def open_api(path: Path, *, systemd_credential: bool = False) -> WorkerApi:
    if WINDOWS:
        from . import _windows

        _windows.verify(path)
    url, key = _file_key(str(path), os.environ.get("OILAB_API_URL"), systemd_credential=systemd_credential)
    try:
        return WorkerApi(url, key, verify=os.environ.get("OILAB_CA_BUNDLE") or True)
    except (OSError, ValueError):
        raise WorkerConfigError("서비스 키 파일의 API 주소와 인증서 확인 필요") from None


def service_models(api: WorkerApi) -> list[dict]:
    try:
        identity = api.whoami()
    except ApiError as error:
        messages = {
            401: "401 키 인증 실패. 만료·회수 여부 확인 필요",
            403: "403 접근 거부. 서비스 키의 모델 처리 권한 확인 필요",
            404: "404 서버에 /v1/research-model-workers/me 없음. API 주소와 서버 버전 확인 필요",
        }
        if error.status in messages:
            raise WorkerConfigError(messages[error.status]) from None
        raise ApiError(error.status, None) from None
    if not isinstance(identity, dict) or not isinstance(identity.get("worker"), dict) or not identity["worker"].get("id"):
        raise WorkerConfigError("워커 노드 정보 없음. 서버 버전 확인 필요")
    models = identity.get("models")
    if not isinstance(models, list) or not models or any(not isinstance(m, dict) or not m.get("id") for m in models):
        raise WorkerConfigError("받을 모델 없음. 키에 지정된 모델 확인 필요")
    return models


def redact(text: str) -> str:
    return re.sub(r"axk_[a-zA-Z0-9_-]+", "[키 생략]", text)


def command(*argv: str, display: bool = False) -> None:
    result = subprocess.run(argv, capture_output=True, stdin=subprocess.DEVNULL)
    if result.returncode:
        raise WorkerConfigError(f"{Path(argv[0]).name} 실행 실패 ({result.returncode}). 서비스 상태와 권한 확인 필요")
    if display:
        print(redact(result.stdout.decode("oem" if WINDOWS else "utf-8", errors="replace")), end="")


def systemd_unit(app: str, directory: Path, key: Path, account: str | None) -> str:
    # systemd expands % specifiers throughout the unit. The : prefix disables $ expansion in ExecStart.
    def escape(value: str) -> str:
        if not value.isprintable() or value != value.strip() or "\\" in value:
            raise WorkerConfigError("설치 경로에 제어 문자, 역슬래시 또는 앞뒤 공백 사용 불가")
        return value.replace("%", "%%")

    if account is not None and (account == "root" or not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_.-]*", account)):
        raise WorkerConfigError("--run-as에 root 이외의 실행 계정 이름 필요")
    user = f"User={account}\n" if account else ""
    target = "multi-user.target" if account else "default.target"
    python = escape(sys.executable).replace('"', '\\"')
    return f"""[Unit]
Description=OILAB worker

[Service]
{user}WorkingDirectory={escape(str(directory))}
LoadCredential={CREDENTIAL}:{escape(str(key))}
ExecStart=:"{python}" -I -m oilab._daemon {escape(app)}
Restart=on-failure
RestartPreventExitStatus=78
RestartSec=10s
KillMode=mixed
TimeoutStopSec=infinity
UMask=0077
StandardOutput=journal
StandardError=journal

[Install]
WantedBy={target}
"""


def _linux(args: argparse.Namespace, key: Path | None) -> None:
    system = args.system
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    folder = Path("/etc/systemd/system") if system else config / "systemd/user"
    path = folder / UNIT
    control = ["systemctl"] if system else ["systemctl", "--user"]
    if args.action == "status":
        command(*control, "show", "--property=LoadState,ActiveState,SubState,Result", UNIT, display=True)
    elif args.action == "logs":
        command("journalctl", "--no-pager", "-n", "100", "--unit" if system else "--user-unit", UNIT, display=True)
    elif args.action == "install":
        assert key is not None
        unit = systemd_unit(args.app, Path.cwd(), key, args.run_as)
        folder.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as stream:
            stream.write(unit)
        command(*control, "daemon-reload")
        command(*control, "enable", "--now", UNIT)
    else:
        if path.is_symlink() or "-I -m oilab._daemon " not in path.read_text(encoding="utf-8"):
            raise WorkerConfigError("OILAB SDK로 등록한 서비스 파일 확인 필요")
        command(*control, "disable", "--now", UNIT)
        path.unlink()
        command(*control, "daemon-reload")


def manage(args: argparse.Namespace) -> int:
    value, path = take_credentials()
    if not WINDOWS and sys.platform != "linux":
        raise WorkerConfigError("서비스는 Linux와 Windows에서만 지원")
    system = getattr(args, "system", False)
    key = None
    if args.action in ("install", "protect"):
        path = args.key_file if args.key_file is not None else path
        _check_sources(value, path)
        if not path:
            raise KeyConfigError("SERVICE_KEY_MISSING", "서비스 키 파일 경로 필요 · --key-file 또는 OILAB_SERVICE_KEY_FILE 설정")
        key = Path(path).absolute()
    try:
        if WINDOWS:
            from . import _windows

            _windows.require_extra()
            if args.action == "protect":
                _windows.require_admin()
                assert key is not None
                _windows.protect(key)
                return 0
        if args.action == "install":
            if not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*(?::[A-Za-z_]\w*)?", args.app):
                raise WorkerConfigError("앱 이름은 모듈:변수 형식으로 입력 필요")
            if not WINDOWS and system != bool(args.run_as):
                raise WorkerConfigError("시스템 서비스는 --system과 --run-as를 함께 지정")
            if system:
                import pwd

                try:
                    account = pwd.getpwnam(args.run_as)
                except KeyError:
                    raise WorkerConfigError("--run-as에 등록된 Linux 계정 필요") from None
                if account.pw_uid == 0:
                    raise WorkerConfigError("--run-as에 root 이외의 실행 계정 필요")
            assert key is not None
            with closing(open_api(key)) as api:
                service_models(api)
        if WINDOWS:
            _windows.manage(args, key)
        else:
            _linux(args, key)
    except FileExistsError:
        raise WorkerConfigError("서비스 파일이 이미 있음. 기존 서비스 확인 필요") from None
    except OSError as error:
        raise WorkerConfigError(f"서비스 설정 실패 ({type(error).__name__}). 경로와 권한 확인 필요") from None
    return 0
