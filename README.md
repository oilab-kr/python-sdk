# OILAB Python SDK

기관의 모델을 OILAB에 연결하는 Python SDK입니다. 모델을 부르는 함수(핸들러) 하나만 쓰면 나머지는 SDK가 맡습니다. 실행 요청 받기, 입력 파일 다운로드, 결과 업로드, 완료·실패 보고가 여기에 들어갑니다. 이 SDK로 띄운 프로세스를 **워커 노드**라고 부릅니다.

- 워커 노드는 OILAB API와 파일 저장소, 두 곳으로 나가는 HTTPS 연결만 씁니다. 들어오는 포트는 열지 않아도 됩니다.
- Python 3.10 이상과 `httpx`가 필요합니다. [Windows 서비스](docs/service.md#windows-서비스)로 실행할 때만 `pywin32`를 함께 설치합니다.

## 설치

Linux:

```sh
python -m venv .venv
. .venv/bin/activate
```

Windows PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

두 곳 공통:

```sh
pip install "oilab @ git+https://github.com/oilab-kr/python-sdk@main"
oilab-worker --version
```

Windows에서 가상환경 켜기가 막히면 [1장의 SDK 설치](docs/guide/01-install.md#sdk-설치)를 보세요.

- 운영 장비에서는 `@main` 대신 [Releases](https://github.com/oilab-kr/python-sdk/releases)의 태그(`@<태그>`)를 적어 버전을 고정하세요.
- 인터넷에 직접 나가지 못하는 장비라면 [문제 해결](docs/troubleshooting.md#설치할-때-github에-닿지-않음)을 보세요.

## 키 받기

모델 처리 권한이 있는 **서비스 키**가 필요합니다. 발급 화면에서 JSON 파일을 다운로드하세요. 이 파일은 발급할 때만 받을 수 있습니다. 잃어버리면 키를 다시 발급받으세요.

- OILAB의 권한 규칙이 처리할 수 있는 모델을 정합니다. 허용 모델을 바꿔도 키는 그대로 쓸 수 있습니다.
- 키 파일은 모델 폴더 밖에 두고 실행 계정만 읽도록 설정하세요. 키 값을 코드, 저장소, 명령줄에 적지 마세요.
- 직접 실행할 때는 [환경변수](docs/configuration.md#환경변수)로 파일 경로나 키 값 중 하나만 지정하세요. [서비스 등록](docs/service.md)에는 파일 경로가 필요합니다.

## 모델 연결

모델 폴더에 `app.py`를 만듭니다. 아래 예시는 숫자 `x`를 받아 숫자 `y`를 냅니다.

```python
# app.py
import json
from pathlib import Path

from oilab import HandlerError, Worker

worker = Worker(model_files=["model/weights.json"])  # 지문을 계산할 모델 파일


@worker.setup
def load():
    # 핸들러 프로세스마다 한 번 실행됩니다. 돌려준 값은 핸들러의 세 번째 인수가 됩니다.
    return json.loads(Path("model/weights.json").read_text(encoding="utf-8"))


@worker.handler()
def predict(inputs, ctx, model):
    if "x" not in inputs:
        raise HandlerError("unsupported-input")
    return {"y": model["a"] * inputs["x"] + model["b"]}
```

모델 파일의 지문을 계산합니다. 서버에 연결하지 않으므로 키 없이도 됩니다.

Linux:

```sh
mkdir -p model
echo '{"a": 2, "b": 1}' > model/weights.json
```

Windows PowerShell:

```powershell
New-Item -ItemType Directory -Force model | Out-Null
Set-Content -Encoding ascii model\weights.json '{"a": 2, "b": 1}'
```

두 곳 공통:

```sh
oilab-worker fingerprint app:worker
```

Windows에서는 `app.py`를 UTF-8로 저장하세요.

- 출력된 `weightFingerprints`를 모델을 OILAB에 등록할 때 함께 넣으세요. 가중치나 코드가 바뀌면 지문도 바뀌므로 새 버전으로 다시 등록해야 합니다.
- `inputs`와 결과의 키는 등록한 입력·출력 항목의 이름과 같아야 합니다.
- 입력 타입별 값, 결과 파일, 진행·취소, Python이 아닌 모델은 [핸들러](docs/handlers.md)에, 동작하는 예제는 [`examples/`](examples/)에 있습니다. 환경변수 전체와 동시 처리는 [설정](docs/configuration.md)에 있습니다.

## 실행

[환경변수](docs/configuration.md#환경변수)를 설정한 다음 모델 폴더에서 실행하세요. `app:worker`는 모듈과 변수 이름입니다. 생략하면 `app.py`의 `worker`를 찾습니다.

Linux:

```sh
export OILAB_API_URL=https://api.oilab.kr
export OILAB_SERVICE_KEY_FILE=/etc/oilab/service-key.json
```

Windows PowerShell:

```powershell
$env:OILAB_API_URL = 'https://api.oilab.kr'
$env:OILAB_SERVICE_KEY_FILE = 'C:\ProgramData\OILABWorker\service-key.json'
```

두 곳 공통:

```sh
oilab-worker test app:worker    # 모델마다 핸들러·게시 여부·지문을 점검
oilab-worker run app:worker     # 실행 요청을 계속 받아 처리
```

Windows의 키 파일 위치와 권한은 [상시 실행](docs/service.md#2-키-파일-권한-설정)을 따릅니다. `service protect`를 실행한 파일은 관리자와 서비스 계정만 읽으므로 `oilab-worker test`·`once`·`run`도 관리자 PowerShell에서 실행합니다.

- 실행 한 건만 처리하고 끝내려면 `oilab-worker once app:worker`를 쓰세요.
- Linux에서 `run`은 SIGTERM이나 Ctrl+C를 받으면 다음 실행을 요청하지 않고 이미 받은 실행을 마친 뒤 끝납니다.
- Windows 콘솔에서 Ctrl+C를 누르면 처리 중인 실행이 `model-error`로 끝날 수 있습니다. 실행을 마친 뒤 중지하려면 [Windows 서비스](docs/service.md#windows-서비스)로 실행하고 관리자 PowerShell에서 `Stop-Service OILABWorker`로 서비스 제어 관리자(SCM)에 중지를 요청하세요.

### 상시 실행

부팅할 때 자동으로 시작하려면 [Linux systemd](docs/service.md#linux-systemd) 또는 [Windows 서비스](docs/service.md#windows-서비스)로 등록하세요. `oilab-worker service`로 등록(`install --key-file <경로>`), 상태와 로그 확인(`status`, `logs`), 등록 해제(`uninstall`)를 할 수 있습니다.

## 문제 해결

명령이 실패하면 표준 오류의 마지막 줄을 보세요.

| 마지막 줄                   | 먼저 할 일                                                               |
| --------------------------- | ------------------------------------------------------------------------ |
| `설정 오류 [SERVICE_KEY_…]` | 키 파일의 경로와 읽기 권한, 환경변수 중복 여부 확인                      |
| `403 FORBIDDEN`             | 서비스 키에 대상 모델의 처리 권한이 있는지 확인                          |
| `설정 오류: …`              | 환경변수, `model_files` 경로, 핸들러 등록 확인                           |
| `키 인증 실패: …`           | 키가 삭제되었거나 만료됨. 키를 새로 발급받아 교체                        |
| `연결 실패: …`              | API 주소, 방화벽, 프록시(`HTTPS_PROXY`), 사설 CA(`OILAB_CA_BUNDLE`) 확인 |
| `점검 실패: …`              | 표준 출력에서 문제가 있는 모델과 이유 확인                               |

실행이 실패한 이유와 로그 문구별 대처는 [문제 해결](docs/troubleshooting.md)에 있습니다.

자세한 절차와 예제는 [개발 안내](docs/guide/README.md)와 [CLI](docs/cli.md)를 보세요.

## 보안 신고와 기여

- 보안 문제는 공개 이슈에 올리지 말고 [SECURITY.md](SECURITY.md)의 방법으로 알려 주세요.
- 이슈와 풀 리퀘스트는 [CONTRIBUTING.md](CONTRIBUTING.md)를 보세요.

## 라이선스

[Apache License 2.0](LICENSE)
