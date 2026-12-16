"""Windows service support. Import pywin32 only on a Windows service command."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import logging
import os
import stat
import struct
import subprocess
import sys
import sysconfig
import threading
from collections import deque
from logging.handlers import RotatingFileHandler
from pathlib import Path

from ._service import command, redact
from .worker import WorkerConfigError

NAME = "OILABWorker"
ACCOUNT = rf"NT SERVICE\{NAME}"
LOG = Path("logs") / "worker.log"
# The key is provisioned before sc create, so the virtual account is not yet resolvable.
# Service SIDs use the five little-endian DWORDs of the uppercase UTF-16LE name's SHA-1.
_digest = hashlib.sha1(NAME.upper().encode("utf-16le"), usedforsecurity=False).digest()
SERVICE_SID = "S-1-5-80-" + "-".join(map(str, struct.unpack("<5I", _digest)))
KEY_ACL = f"D:P(A;;FA;;;BA)(A;;FR;;;{SERVICE_SID})"
ROOT_ACL = f"D:P(A;;FA;;;BA)(A;;FRFX;;;{SERVICE_SID})"
LOG_ACL = f"D:P(A;OICI;FA;;;BA)(A;OICI;0x1301bf;;;{SERVICE_SID})"


def require_extra() -> None:
    try:
        import win32security  # noqa: F401
    except ImportError:
        raise WorkerConfigError("Windows 서비스는 oilab[windows-service] 설치 필요") from None


def require_admin() -> None:
    if not ctypes.windll.shell32.IsUserAnAdmin():
        raise WorkerConfigError("서비스 키 파일 권한 설정은 관리자 PowerShell에서 실행 필요")


def _protect(path: Path, acl: str) -> None:
    import win32security as security

    descriptor = security.ConvertStringSecurityDescriptorToSecurityDescriptor(acl, 1)
    security.SetNamedSecurityInfo(
        str(path), security.SE_FILE_OBJECT,
        security.DACL_SECURITY_INFORMATION | security.PROTECTED_DACL_SECURITY_INFORMATION,
        None, None, descriptor.GetSecurityDescriptorDacl(), None,
    )


def _check_owner(path: Path) -> None:
    import win32api
    import win32con
    import win32security as security

    info = security.GetNamedSecurityInfo(str(path), security.SE_FILE_OBJECT, security.OWNER_SECURITY_INFORMATION)
    owner = security.ConvertSidToStringSid(info.GetSecurityDescriptorOwner())
    token = security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    user = security.ConvertSidToStringSid(security.GetTokenInformation(token, security.TokenUser)[0])
    if path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT or owner not in ("S-1-5-32-544", "S-1-5-18", user):
        raise WorkerConfigError("서비스 파일·폴더 소유자와 연결 경로 확인 필요")


def secure_directory(path: Path) -> None:
    _check_owner(path)
    _protect(path, ROOT_ACL)
    logs = path / LOG.parent
    logs.mkdir(exist_ok=True)
    _check_owner(logs)
    _protect(logs, LOG_ACL)


def protect(path: Path) -> None:
    _check_owner(path)
    if not path.is_file():
        raise WorkerConfigError("서비스 키 JSON 파일 경로 확인 필요")
    _protect(path, KEY_ACL)


def verify(path: Path) -> None:
    import win32security as security

    descriptor = security.GetNamedSecurityInfo(str(path), security.SE_FILE_OBJECT, security.DACL_SECURITY_INFORMATION)
    expected = security.ConvertStringSecurityDescriptorToSecurityDescriptor(KEY_ACL, 1).GetSecurityDescriptorDacl()
    actual = descriptor.GetSecurityDescriptorDacl()
    if (
        path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
        or not descriptor.GetSecurityDescriptorControl()[0] & 0x1000  # SE_DACL_PROTECTED
        or actual is None
        or actual.GetAceCount() != 2
        or any(actual.GetAce(i) != expected.GetAce(i) for i in range(2))
    ):
        raise WorkerConfigError("키 파일 권한 오류. 관리자로 oilab-worker service protect 실행 필요")


# The Windows venv launcher spawns a different PID. SCM must start the interpreter
# that calls StartServiceCtrlDispatcher. Load only this venv's packages and .pth
# files (including pywin32's bootstrap), keeping the venv executable for spawn.
_BOOTSTRAP = (
    "import site,sys;"
    "sys.prefix=sys.exec_prefix=sys.argv.pop(1);"
    "sys.executable=sys.argv.pop(1);"
    "site.addsitedir(sys.argv.pop(1));"
    "from oilab._daemon import main;"
    "sys.exit(main())"
)


def install_commands(sc: str, app: str, directory: Path, key: Path, *, start: bool = True) -> list[list[str]]:
    binary = subprocess.list2cmdline([
        sys._base_executable, "-I", "-S", "-c", _BOOTSTRAP, sys.prefix, sys.executable,
        sysconfig.get_path("purelib"), app, str(directory), str(key),
    ])
    if "%" in binary:
        raise WorkerConfigError("Windows 서비스 설치 경로에 % 사용 불가")
    commands = [
        [sc, "create", NAME, "binPath=", binary, "start=", "auto", "obj=", ACCOUNT, "DisplayName=", "OILAB Worker"],
        [sc, "sidtype", NAME, "unrestricted"],
        [sc, "failure", NAME, "reset=", "86400", "actions=", "restart/10000/restart/30000/restart/60000"],
    ]
    if start:
        commands.append([sc, "start", NAME])
    return commands


def _directory() -> Path:
    return Path(os.environ["ProgramData"]) / NAME


def manage(args: argparse.Namespace, key: Path | None) -> None:
    import win32service
    import win32serviceutil

    sc = str(Path(os.environ["SystemRoot"]) / "System32/sc.exe")
    if args.action == "install":
        assert key is not None
        folder = _directory()
        folder.mkdir(exist_ok=True)
        secure_directory(folder)
        for argv in install_commands(sc, args.app, Path.cwd(), key, start=not args.no_start):
            command(*argv)
    elif args.action == "status":
        command(sc, "query", NAME, display=True)
    elif args.action == "logs":
        with (_directory() / LOG).open(encoding="utf-8") as stream:
            print(redact("".join(deque(stream, maxlen=100))), end="")
    else:
        state = win32serviceutil.QueryServiceStatus(NAME)[1]
        if state not in (win32service.SERVICE_STOP_PENDING, win32service.SERVICE_STOPPED):
            command(sc, "stop", NAME)
        # Wait for STOPPED, including when an operator already requested a stop.
        win32serviceutil.WaitForServiceStatus(NAME, win32service.SERVICE_STOPPED, 86400)
        command(sc, "delete", NAME)


def dispatch(app: str, directory: Path, key: Path) -> None:
    import servicemanager
    import win32service
    import win32serviceutil

    from ._daemon import CONFIG_ERROR, Daemon, Formatter

    class Service(win32serviceutil.ServiceFramework):
        _svc_name_ = NAME
        _svc_display_name_ = "OILAB Worker"

        def __init__(self, args):
            self.daemon = Daemon()
            self.done = threading.Event()
            super().__init__(args)

        def SvcStop(self):
            self.daemon.stop()
            self._pending()
            threading.Thread(target=self._heartbeat, daemon=True).start()

        SvcShutdown = SvcStop

        def _pending(self):
            self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING, waitHint=30000)

        def _heartbeat(self):
            while not self.done.wait(10):
                self._pending()

        def SvcDoRun(self):
            try:
                folder = _directory()
                handler = RotatingFileHandler(folder / LOG, maxBytes=5 * 1024**2, backupCount=3, encoding="utf-8")
                handler.setFormatter(Formatter("%(asctime)s %(levelname)s %(message)s"))
                logging.basicConfig(level=logging.INFO, handlers=[handler])
                os.chdir(directory)
                result = self.daemon.run(app, key)
                if result == CONFIG_ERROR:
                    raise RuntimeError("OILAB worker configuration error")
                if result:
                    # An unexpected exit triggers SCM recovery. A reported configuration error does not.
                    logging.shutdown()
                    os._exit(result)
            finally:
                self.done.set()

    servicemanager.Initialize()
    servicemanager.PrepareToHostSingle(Service)
    servicemanager.StartServiceCtrlDispatcher()
