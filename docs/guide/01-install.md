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

- 운영 장비에서는 출시 태그로 고정하세요. 버전을 올리는 방법은 [버전 올리기와 호환](../upgrading.md)에 있습니다.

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

## 첫 확인

설치가 끝나면 두 가지만 확인하세요. 둘 다 서버에 연결하지 않습니다.

```sh
oilab-worker --version
python -c "from oilab import Worker, HandlerError; print('ok')"
```

첫 줄은 SDK 버전을 한 줄로 내고 둘째 줄은 `ok`를 냅니다. 안 되면 가상환경이 켜져 있는지 확인하세요.

## 명령을 실행하는 폴더

| 명령                                           | 폴더                                                                        |
| ---------------------------------------------- | --------------------------------------------------------------------------- |
| `oilab-worker fingerprint`·`test`·`once`·`run` | 모델 폴더. 예시는 `examples/detection`. `model_files`의 경로가 이 폴더 기준 |
| `pytest`, 안내의 Python 코드                   | SDK 폴더. 파일 경로는 `examples/json/detection/spec.json`처럼 적음          |

모델 폴더(`examples/detection`)는 아래처럼 놓입니다.

```text
detection/
  app.py                 핸들러 코드(`app:worker`)
  model/detector.json    모델 파일. 지문에 들어감
  input/leaf.png         시험용 입력
```

`app:worker`는 `app.py` 안의 `worker` 변수를 뜻합니다. 모든 `oilab-worker` 명령이 이 표기를 받습니다.

다음 장은 [2. 모델을 핸들러로 감싸기](02-handler.md)입니다.
