# 핸들러와 입력·출력

핸들러는 실행 한 건의 입력을 받아 결과를 돌려주는 함수입니다. 입력과 결과의 이름·형식·크기는 OILAB에 등록한 모델의 입출력 항목 목록이 정합니다. SDK는 그 값을 Python 값과 파일로 바꿔 핸들러에 넘기고 결과의 최종 검사는 API가 합니다.

## 서명과 등록

```python
from oilab import Worker

worker = Worker(model_files=["weights/model.pt", "src/"])


@worker.setup
def load():
    return load_model("weights/model.pt")


@worker.handler()                  # 키가 받는 모든 모델
def predict(inputs, ctx, model):   # model = setup이 돌려준 값
    ...
    return {"score": 0.7}
```

- 서명은 `fn(inputs, ctx)` 또는 `fn(inputs, ctx, state)`입니다. `state`는 `@worker.setup`이 돌려준 값이고 setup이 없으면 `None`입니다.
- `@worker.setup`은 핸들러 프로세스마다 첫 실행 전에 한 번 돕니다. 모델은 여기서 적재하세요. setup에서 예외가 나면 그 프로세스가 받는 실행은 모두 `model-error`로 끝납니다.
- 모델마다 함수를 나누려면 `@worker.handler("<모델 ID>")`를 씁니다. 같은 모델 ID에 둘을 등록하면 `ValueError`가 납니다. 모델 ID를 지정한 핸들러가 ID 없는 핸들러보다 먼저 쓰입니다.
- 핸들러와 setup은 모듈 맨 위에 정의한 함수여야 합니다. 핸들러는 별도 프로세스에서 돌기 때문에 SDK가 함수를 그 프로세스로 넘기는데 람다나 안쪽 함수는 넘길 수 없습니다.
- 핸들러 프로세스의 작업 폴더는 `Worker(base_dir=...)`이고 기본값은 워커 노드를 띄운 폴더입니다. 상대 경로는 이 폴더를 기준으로 합니다.

## 등록할 모델의 장비 정보

`oilab-worker run`과 `once`는 일을 받기 전에 키가 맡은 모델별로 SDK·Python·운영체제, 처리기 이름과 파일 지문을 보냅니다. 파일은 이름과 종류, 크기, SHA-256만 보냅니다. 이름이 겹치면 경로 지문의 앞 12자를 붙입니다. 장비의 경로와 호스트 이름, 환경변수 목록, 외부 명령 인자는 보내지 않습니다.

처리 시간은 초 단위로, 동시 처리 수는 이 모델에 허용할 수로 적으세요. 장비 전체의 동시 처리 수와 다를 수 있습니다. 예를 들어 CPU에서 한 건에 약 2.4초가 걸리고 두 건까지 동시에 처리한다면 다음과 같이 선언합니다.

```python
@worker.handler(report={
    "gpu": "CPU", "secondsPerItem": 2.4, "concurrency": 2,
    "operatingHours": {"always": True}, "codeVersion": "0.3.1",
    "inputs": [{"name": "x", "direction": "input", "label": "측정값", "type": "number", "required": True}],
    "outputs": [{"name": "score", "direction": "output", "label": "점수", "type": "number", "required": True}],
    "inputLimits": "한 번에 한 건",
})
def predict(inputs, ctx):
    return {"score": inputs["x"] * 2}
```

`worker.command`에도 같은 `report`를 지정할 수 있습니다. 입출력 선언을 생략하면 등록자가 포털에서 보충할 수 있습니다. 장비 정보가 바뀌면 설정을 고치고 워커를 다시 실행하세요. 등록자가 확인하고 게시하기 전까지 기존 게시본은 그대로입니다.

## 입력 값

`inputs`는 입력 항목 이름을 키로, 값을 값으로 하는 `dict`입니다. 빠진 선택 항목은 키가 없으니 `inputs.get("min_score", 기본값)`처럼 읽으세요.

| 항목 타입                               | 핸들러가 받는 값                                                                 |
| --------------------------------------- | -------------------------------------------------------------------------------- |
| `number`, `boolean`, `category`, `text` | Python의 숫자, `bool`, `str`                                                     |
| `image`, `file`                         | `InputFile`                                                                      |
| `table`                                 | 값으로 오면 `Table`, CSV 파일로 오면 `InputFile`. 둘 다 `.rows`로 행 목록을 읽음 |
| `spectrum`                              | 값으로 오면 숫자 목록, 파일로 오면 `InputFile`                                   |

- `InputFile`의 필드는 `path`(다운로드한 경로), `sha256`, `media_type`, `name`(업로드한 사람이 붙인 이름), `scanned`입니다.
- `scanned`는 바이러스 검사를 통과한 파일이면 `True`, 검사 상한보다 커서 검사하지 못한 파일이면 `False`, 기관이 보관한 입력이면 `None`입니다.
- SDK는 파일을 다운로드해 SHA-256을 대조한 뒤에 넘깁니다. 값이 다르면 핸들러를 부르지 않고 `input-unreadable`로 끝냅니다.
- `Table.rows`는 값을 그대로(숫자는 숫자로) 주고 `InputFile.rows`는 CSV의 문자열을 그대로(숫자도 `str`로) 줍니다. 두 경우를 다 받으려면 `float(row["열"])`처럼 바꿔 쓰세요. 행 목록의 값은 플랫폼이 정의대로 검사하지만 CSV 파일의 내용은 읽지 않습니다. CSV의 빠진 셀은 `None`이고 `float(None)`은 `TypeError`이며 `NaN`도 `float()`를 통과하므로, 필수 열·셀, `math.isfinite()`, 범위, 행 수를 모델에서 확인하세요([입력 받기](guide/04-inputs.md#표-table)).
- 표의 열은 `samples.temperature`처럼 `표.열` 이름의 항목으로 등록합니다. 행의 키는 열 이름(`temperature`)입니다.

### 기관이 보관한 입력

반출할 수 없는 입력은 플랫폼에 업로드하지 않고 기관 서버에 둡니다. 이때 실행 입력에는 논리 이름과 SHA-256만 실립니다.

```python
worker = Worker(model_files=[...], local_inputs={"cohort-2025": "data/cohort-2025.csv"})
```

- SDK는 실행 입력의 `{"institutionRef": "cohort-2025", "sha256": "..."}`를 `local_inputs`의 경로로 바꾸고 SHA-256을 대조합니다.
- `local_inputs`에 없는 이름이거나 지문이 다르면 `input-unreadable`로 끝납니다.

## 결과 값

핸들러는 출력 항목 이름을 키로, 값을 값으로 하는 `dict`를 돌려줍니다.

| 항목 타입                   | 돌려줄 값                                                                                                                               |
| --------------------------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| `number`, `boolean`, `text` | 숫자, `bool`, `str`                                                                                                                     |
| `label-score`               | `[{"label": "leaf", "score": 0.9}, ...]`                                                                                                |
| `box`                       | `[{"label": "leaf", "x1": 0.1, "y1": 0.2, "x2": 0.4, "y2": 0.5}, ...]`. 좌표 이름과 단위는 항목의 형식(`xyxy`·`xywh`, 비율·픽셀)을 따름 |
| `table`                     | 행 `dict`의 목록, 또는 CSV 파일                                                                                                         |
| `mask`                      | `[{"label": "leaf", "points": [[0, 0], [10, 0], [10, 10]]}, ...]`(점은 `[x, y]` 셋 이상), 또는 파일 경로                                |
| `image`, `file`             | `ctx.output_path()`가 준 경로                                                                                                           |

- 값은 JSON으로 적을 수 있어야 합니다. `NaN`·무한대나 JSON이 아닌 객체를 넣으면 `model-error`로 끝납니다.
- 완료 보고의 값이 항목에 맞는지(필수 항목, 범위, 라벨 목록)는 API가 검사합니다. 맞지 않으면 실행은 「결과 형식 오류」(`OUTPUT_INVALID`)로 끝납니다.
- 결과 파일의 형식·크기는 업로드할 때 따로 검사합니다. 거부되면 SDK가 그 실행을 `model-error`로 보고하고 실행은 `WORKER_FAILED`로 끝납니다(`OUTPUT_INVALID`가 아님).
- 결과를 미리 검사하는 Schema는 실행 버전의 `jsonSchema`입니다([입력·출력 정의 JSON](guide/03-io-spec.md#파생-json-schema)).

### 결과 파일

```python
overlay = ctx.output_path("overlay", ".png")
image.save(overlay)
return {"overlay": overlay}
```

- 파일 결과는 `ctx.output_path(항목, 확장자)`가 준 경로에 쓰고 그 경로를 그대로 돌려주세요. 결과 폴더(`ctx.output_dir`) 밖의 경로, 심볼릭 링크, 빈 파일은 `model-error`가 됩니다.
- 파일 형식은 확장자로 정합니다. 확장자로 알 수 없으면 `ctx.output_path("mask", ".bin", media_type="text/plain")`처럼 형식을 적으세요. 형식은 [지금 실행할 수 있는 파일 형식](guide/03-io-spec.md#지금-실행할-수-있는-파일-형식)의 값이어야 하고(TIFF·NIfTI·ZIP은 업로드가 거부됩니다), 명세 검사는 이를 보지 않습니다.
- 등록한 형식(`formats`)이나 크기 상한(`maxBytes`)을 벗어나면 API가 업로드를 거부합니다. 다음 시도에서도 같은 파일이 나오므로 SDK는 그 실행을 바로 `model-error`로 끝냅니다.

## 파일이 오가는 길

입출력 파일은 API를 거치지 않고 파일 저장소와 직접 주고받습니다.

- 입력: SDK가 API에서 미리 서명한 다운로드 주소를 받아 바로 다운로드합니다.
- 결과: SDK가 파일 이름·크기·SHA-256·형식을 API에 알리고 받은 미리 서명한 주소로 한 번에 업로드합니다(HTTP PUT 한 번). 파일은 디스크에서 나눠 읽어 보내므로 메모리에 한꺼번에 올리지 않습니다.
- 미리 서명한 주소는 수명이 짧습니다. 서비스 키는 파일 저장소로 보내지 않습니다.
- 파일 하나는 항목의 `maxBytes`와 플랫폼 상한 50MiB 가운데 작은 쪽을 넘지 못합니다. 아주 큰 결과를 여러 조각으로 나눠 업로드하는 기능은 준비 중입니다.

## 진행과 취소

```python
for i, batch in enumerate(batches):
    ctx.raise_if_cancelled()
    run(batch)
    ctx.progress((i + 1) / len(batches))
```

- `ctx.progress(0~1)`로 적은 값은 다음 임대 연장 때 API로 전달됩니다.
- `ctx.cancelled`가 참이 된 실행은 보고하지 않습니다. setup이 길어져 핸들러를 부르기 전에 기한이 지나거나 멈춤 알림이 오면 핸들러를 아예 부르지 않습니다. 그 뒤 핸들러가 값을 돌려주거나 `HandlerError`를 내도 SDK는 업로드·완료·실패 보고를 하지 않으니 `ctx.raise_if_cancelled()`로 바로 멈추세요.
- 취소, 실행 기한 도달, 임대 잃음, 연장 실패로 임대가 끝나면 `ctx.cancelled`가 참이 됩니다. 그 뒤 10초 안에 핸들러가 끝나지 않으면 SDK가 핸들러 프로세스와 그 프로세스가 띄운 프로그램을 모두 끝내고 프로세스를 새로 띄웁니다. 이때 setup도 다시 돕니다.
- `ctx`에는 그 밖에 `run_id`, `attempt_no`, `purpose`(`try` 체험·`general` 일반·`reproduction` 재현 확인), `model_id`, `output_dir` 필드가 있습니다.

## 실패 보고

```python
from oilab import HandlerError

if image.media_type != "image/png":
    raise HandlerError("unsupported-input")
raise HandlerError("resource-exhausted", "CUDA OOM at batch 3", summary="GPU 메모리 부족")
```

| 코드                 | 쓰는 경우                               |
| -------------------- | --------------------------------------- |
| `input-unreadable`   | 입력을 읽을 수 없음(깨진 파일, 빠진 열) |
| `unsupported-input`  | 읽었지만 이 모델이 다루지 않는 입력     |
| `resource-exhausted` | 메모리·디스크·GPU 부족                  |
| `model-error`        | 그 밖의 모델 오류                       |

- 네 코드 밖의 값을 주면 `ValueError`가 납니다. `HandlerError`가 아닌 예외는 모두 `model-error`로 처리됩니다.
- 두 번째 인수(메시지)와 traceback은 기관 서버의 로그에만 남습니다.
- 플랫폼으로 가는 것은 `summary`뿐입니다(500자까지). 미리 정한 문장만 넣고 입력 값·경로·파일 내용은 넣지 마세요.

## Python이 아닌 모델

```python
worker.command(None, ["Rscript", "run.R"], model_files=["run.R", "model.rds"])
```

- 첫 인수는 모델 ID입니다. `None`이면 키가 받는 모든 모델에 쓰입니다. 같은 모델 ID에 핸들러와 명령을 함께 둘 수 없습니다.
- 프로그램은 `OILAB_INPUT_JSON` 파일에서 입력을 읽고 `OILAB_OUTPUT_JSON` 파일에 결과 객체를 씁니다. 종료 코드 0이 성공이고 그 밖의 코드는 `model-error`입니다.
- 입력 JSON에서 파일은 `{"path", "sha256", "mediaType", "name"}`이고 값으로 온 표는 행 목록입니다.
- 결과 파일은 `OILAB_OUTPUT_DIR` 안에 쓰고 결과 JSON에 `{"file": "<그 폴더 안의 이름>"}`으로 적습니다. 형식을 지정하려면 `"mediaType"`도 함께 적으세요.
- 취소되면 SDK가 프로그램에 종료를 요청합니다. [Windows의 하위 프로세스 처리](service.md#실행-취소와-서비스-중지)를 참고하세요. 프로그램에 서비스 키 값이나 파일 경로를 환경변수로 넘기지 않습니다.
