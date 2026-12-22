# 설정

## 환경변수

[키를 발급받은 뒤](../README.md#키-받기) 직접 실행할 때 설정하세요. [서비스](service.md)는 JSON 파일에서 API 주소와 키를 읽습니다.

| 이름                     | 용도                                                                   |
| ------------------------ | ---------------------------------------------------------------------- |
| `OILAB_SERVICE_KEY_FILE` | 발급받은 서비스 키 JSON 파일 경로                                      |
| `OILAB_SERVICE_KEY`      | 비밀 관리 도구에서 직접 전달한 서비스 키 값                            |
| `OILAB_API_URL`          | 호출할 API 주소. 키 값을 직접 쓸 때 필수                               |
| `OILAB_IMAGE_DIGEST`     | 컨테이너 이미지 다이제스트(`sha256:<64자리 16진수>`). 모델 지문에 포함 |
| `OILAB_CA_BUNDLE`        | 사설 CA 번들 파일 경로                                                 |
| `HTTPS_PROXY`            | HTTPS 프록시 주소                                                      |

서비스 키 파일을 다운로드하고 다음처럼 설정하세요. Linux에서는 실행 계정이 소유한 파일에 `chmod 600`으로 권한을 설정하세요.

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

Windows의 키 파일 위치와 권한은 [상시 실행](service.md#2-키-파일-권한-설정)을 따릅니다. `service protect`를 실행한 파일은 관리자와 서비스 계정만 읽으므로 `oilab-worker test`·`once`·`run`도 관리자 PowerShell에서 실행합니다.

- `OILAB_SERVICE_KEY_FILE`과 `OILAB_SERVICE_KEY` 중 하나만 설정하세요. 둘 다 값이 있으면 요청을 보내지 않습니다.
- 파일을 쓰면 SDK가 파일의 API 주소로 연결합니다. `OILAB_API_URL`이나 `Worker(api_url=...)`에 다른 주소를 지정하면 연결하지 않습니다.
- `Worker(key=...)`에 직접 전달한 키가 환경변수보다 우선합니다. 두 변수를 함께 설정하면 이때도 오류가 납니다.
- SDK는 연결할 때와 핸들러 준비·실행 전에 두 환경변수를 지웁니다. `worker.command()`로 실행한 프로그램에도 넘기지 않습니다. 앱이 직접 출력한 키나 입력 내용은 로그에 남을 수 있습니다.

## 나가는 연결

- OILAB API와 파일 저장소로 나가는 HTTPS(443)만 쓰고 들어오는 포트는 열지 않습니다. 나가는 접속을 막는 망에서만 두 호스트 이름에 대한 연결을 허용하도록 요청하세요. 평문 HTTP는 같은 장비의 `localhost`, `127.0.0.1`, `::1`에서만 허용합니다.
- 워커 노드는 한 번에 최대 25초까지 실행 요청을 기다립니다. 연결이 끊기면 다시 시도합니다. 처리 중에 연결이 끊겨 결과를 보고하지 못하면 같은 실행을 다시 받을 수 있습니다.
- 파일은 OILAB이 발급한 임시 주소로 주고받습니다. 키를 파일 저장소에 보내지 않습니다.

## 동시 처리

```python
worker = Worker(model_files=[...], concurrency=2)
```

- `concurrency`만큼 실행을 동시에 받습니다. 자리마다 핸들러 프로세스가 하나씩 있고 setup도 자리마다 돌기 때문에, GPU 메모리도 자리 수만큼 씁니다.
- 등록할 때 정한 동시 처리 수보다 `concurrency`가 크면 남는 자리는 쉽니다.

## 작업 폴더

- 실행마다 임시 폴더를 만들어 입력을 다운로드하고 결과를 쓰며 실행이 끝나면 지웁니다. 위치는 `Worker(work_dir=...)`로 정하고 기본값은 시스템 임시 폴더입니다.
- 큰 입력을 다룬다면 `work_dir`를 여유 있는 디스크에 두세요.

## 모델 지문

OILAB은 등록한 모델 버전마다 지문을 고정하고 워커 노드는 실행마다 지문을 다시 계산해 보고합니다. 둘이 다르면 그 실행은 `FINGERPRINT_MISMATCH`로 실패합니다. 가중치나 코드가 모르는 사이에 바뀐 채 결과가 나가지 않도록 막는 장치입니다.

- 지문에는 `model_files`에 적은 파일과 폴더 안의 모든 파일(`__pycache__`·`.pyc` 제외), 그리고 `OILAB_IMAGE_DIGEST`가 들어갑니다.
- 파일 하나는 가중치 행이 되고 폴더는 안의 파일마다 코드 묶음 행이 됩니다. 행의 이름은 `model_files`에 적은 경로 그대로입니다(`/` 구분).
- 둘 다 없으면 지문을 낼 수 없어 워커 노드가 시작하지 않습니다.
- 지문은 실행마다 캐시 없이 다시 계산합니다. 가중치가 크면 그만큼 실행 시작이 늦어집니다.
- 모델마다 파일이 다르면 `worker.handler("<모델 ID>", model_files=[...])`처럼 적고 그 모델의 행과 지문은 `oilab-worker fingerprint app:worker --model <모델 ID>`로 뽑으세요. 모델 ID를 빼면 `Worker(model_files=...)`의 파일로 계산합니다.

```sh
oilab-worker fingerprint app:worker
```

```json
{
  "fingerprint": "<64자리 16진수>",
  "weightFingerprints": {
    "image": null,
    "files": [
      {
        "kind": "weight",
        "name": "model/weights.json",
        "sha256": "<64자리 16진수>",
        "size": 17
      }
    ]
  }
}
```

- `weightFingerprints`는 등록명세의 가중치·코드 지문 필드에 그대로 붙여 넣습니다. `fingerprint`는 OILAB이 같은 값을 계산하는지 비교할 때 씁니다.
- 가중치나 코드를 바꾸면 지문이 바뀌므로 새 실행 버전을 등록하고 게시해야 합니다.
- SDK 버전은 지문에 들어가지 않습니다. 다만 컨테이너 이미지 안에서 SDK를 업데이트하거나 `model_files`에 가상환경을 포함하면 지문이 바뀝니다.
