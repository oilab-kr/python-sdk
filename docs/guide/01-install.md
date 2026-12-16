# 1. 설치와 첫 확인

## 준비물

- Python 3.10 이상. `httpx`는 SDK와 함께 설치됩니다. [Windows 서비스](../service.md#windows-서비스)로 실행하려면 `pywin32`도 설치하세요.
- 모델을 돌릴 기관 서버. 워커 노드는 이 서버에서 OILAB로 나가는 HTTPS(443)로만 연결하고 들어오는 연결은 열지 않습니다.
- 설치할 때만 GitHub와 PyPI로 나가는 길이 필요합니다. 길이 없으면 아래 wheel 방법을 쓰세요.

## 소스 받기

PyPI에는 배포하지 않습니다. GitHub에서 소스를 받으세요. 이 안내와 예시(`examples/`), 시험 도우미(`tests/`)가 모두 이 소스에 들어 있고, 안내에 적힌 `docs/…`·`examples/…`·`tests/…` 경로는 이 폴더 기준입니다. 이 폴더를 이 안내에서는 「SDK 폴더」라고 부릅니다.

```sh
git clone https://github.com/oilab-kr/python-sdk oilab-sdk
cd oilab-sdk || exit 1
```

- 운영 장비에서는 출시 태그가 있으면 해당 태그로 고정하세요. 버전을 올리는 방법은 [버전 올리기와 호환](../upgrading.md)에 있습니다.

## SDK 설치

```sh
# SDK 폴더에서
python -m venv .venv
. .venv/bin/activate
pip install .
pip install pytest jsonschema   # 9장의 시험을 돌릴 때만
oilab-worker --version
```

길이 있는 장비에서 의존 패키지까지 wheel로 받아 옮길 수도 있습니다. 두 장비의 Python 버전이 같아야 합니다.

```sh
# 길이 있는 장비의 SDK 폴더에서
pip wheel -w wheels .
# wheels 폴더를 옮긴 뒤 워커 노드 장비
pip install --no-index --find-links wheels oilab
```

## 플랫폼 CLI는 배포 준비 중

등록명세 검사(`spec check`), 예시 파일 업로드(`spec file add`), 모델 등록, 실행 요청·확인은 플랫폼 CLI `oilab`의 `research-model` 명령으로 합니다. 이 CLI는 아직 기관 개발자에게 배포하지 않았고 배포 방식은 정해지는 대로 알립니다. 지금 기관 개발자가 쓰는 길은 이 SDK(`oilab-worker`)와 포털의 등록명세 편집기입니다.

- 이 안내의 `oilab research-model …` 명령은 CLI가 배포된 뒤 쓰는 모양입니다. 그때까지는 OILAB 운영자가 같은 명령을 실행하고, 이 안내는 그런 명령 블록의 첫 줄에 「배포 준비 중」이라고 적습니다.
- 서버에 연결하지 않는 명세의 형식 검사는 SDK에 든 편집기용 JSON Schema로 지금도 할 수 있습니다([3장](03-io-spec.md#등록하기-전에-규칙-검사)).
- 기본 출력은 사람이 읽는 글이고, 이 안내의 JSON 출력은 `--json`을 붙였을 때의 모양입니다. 스크립트와 코딩 에이전트는 늘 `--json`을 붙이세요.
- 서비스 키로 할 수 있는 일은 OILAB의 권한 규칙이 정합니다. 워커 노드에는 모델 처리 권한을 부여하세요. 사람이 모델을 등록하거나 실행을 요청하려면 해당 권한이 있는 계정으로 로그인이 필요합니다([10장](10-connect.md#키와-환경변수)).

## 첫 확인

설치가 끝나면 두 가지만 확인하세요. 둘 다 서버에 연결하지 않습니다.

```sh
oilab-worker --version
python -c "from oilab import Worker, HandlerError; print('ok')"
```

첫 줄은 SDK 버전을 한 줄로 내고 둘째 줄은 `ok`를 냅니다. 안 되면 가상환경이 켜져 있는지 확인하세요.

## 명령을 실행하는 폴더

| 명령                                                                 | 폴더                                                                        |
| -------------------------------------------------------------------- | --------------------------------------------------------------------------- |
| `oilab-worker fingerprint`·`test`·`once`·`run`                       | 모델 폴더. 예시는 `examples/detection`. `model_files`의 경로가 이 폴더 기준 |
| `oilab research-model …`(배포 준비 중), `pytest`, 안내의 Python 코드 | SDK 폴더. 파일 경로는 `examples/json/detection/spec.json`처럼 적음          |

모델 폴더(`examples/detection`)는 아래처럼 놓입니다.

```text
detection/
  app.py                 핸들러 코드(`app:worker`)
  model/detector.json    모델 파일. 지문에 들어감
  input/leaf.png         시험용 입력
```

`app:worker`는 `app.py` 안의 `worker` 변수를 뜻합니다. 모든 `oilab-worker` 명령이 이 표기를 받습니다.

다음 장은 [2. 모델을 핸들러로 감싸기](02-handler.md)입니다.
