# 2. 모델을 핸들러로 감싸기

모델을 부르는 Python 함수 하나(핸들러)를 `app.py`에 적으면 됩니다. 일 받기, 임대 연장, 입력 파일 다운로드, 결과 파일 업로드, 완료·실패 보고는 SDK가 합니다. 아래는 탐지 예시 전체입니다.

```python file=examples/detection/app.py
"""Stand-in detection model: PNG image in → boxes, label scores, a count and an overlay image out.

There is no real network here; boxes come from the image's SHA-256 so the same image always gives the same result.
Swap `detect` for a real model and keep the item names that the model's spec registers:

    inputs:  image (image, image/png), min_score (number, optional)
    outputs: objects (box, xyxy ratio), labels (label-score), count (number), overlay (image, image/png)

Run from this folder:  OILAB_API_URL=https://api.oilab.kr OILAB_SERVICE_KEY_FILE=… oilab-worker run app:worker
"""

import json
import struct
from pathlib import Path

from oilab import HandlerError, Worker

worker = Worker(model_files=["model/detector.json"])


@worker.setup
def load() -> dict:
    return json.loads(Path("model/detector.json").read_text(encoding="utf-8"))


def png_size(path: Path) -> tuple[int, int]:
    head = path.read_bytes()[:24]
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        raise HandlerError("input-unreadable", "not a PNG image")
    return struct.unpack(">II", head[16:24])


@worker.handler()
def detect(inputs: dict, ctx, model: dict) -> dict:
    image = inputs["image"]
    width, height = png_size(image.path)
    if width < 2 or height < 2:
        raise HandlerError("unsupported-input", "image too small")
    min_score = inputs.get("min_score", model["minScore"])
    seed = int(image.sha256[:16], 16)
    objects, labels = [], []
    for index, label in enumerate(model["labels"]):
        score = round(0.5 + ((seed >> (index * 4)) & 0xF) / 32, 4)
        labels.append({"label": label, "score": score})
        if score < min_score:
            continue
        x1 = ((seed >> (index * 3)) % 40) / 100
        y1 = ((seed >> (index * 5)) % 40) / 100
        objects.append({"label": label, "x1": x1, "y1": y1, "x2": round(x1 + 0.3, 2), "y2": round(y1 + 0.3, 2)})
    ctx.progress(0.8)
    ctx.raise_if_cancelled()
    overlay = ctx.output_path("overlay", ".png")
    # A real model would draw the boxes; the stand-in returns the image unchanged.
    overlay.write_bytes(image.path.read_bytes())
    labels.sort(key=lambda entry: entry["score"], reverse=True)
    return {"objects": objects, "labels": labels, "count": len(objects), "overlay": overlay}


if __name__ == "__main__":
    worker.run()
```

코드 첫머리의 `Run from this folder:` 줄은 Linux 표기입니다. Windows PowerShell에서는 [10장](10-connect.md#키와-환경변수)처럼 두 환경변수를 설정한 뒤 `oilab-worker run app:worker`를 실행합니다.

## 구성 요소

| 부분                          | 하는 일                                                                                             |
| ----------------------------- | --------------------------------------------------------------------------------------------------- |
| `Worker(model_files=[...])`   | 모델 파일을 알림. 이 파일들의 SHA-256이 모델 지문이 됨([8장](08-fingerprint-spec.md))               |
| `@worker.setup`               | 핸들러 프로세스마다 한 번 돌고, 돌려준 값이 핸들러의 세 번째 인수(`model`)가 됨. 모델은 여기서 읽음 |
| `@worker.handler()`           | 핸들러 등록. 모델 ID를 빼면 이 키로 받는 모든 모델을 처리함                                         |
| `inputs`                      | 입력 항목 이름 → 값 딕셔너리([4장](04-inputs.md))                                                   |
| `ctx`                         | 실행 정보와 진행·취소, 결과 파일 경로([5장](05-outputs.md))                                         |
| 돌려주는 딕셔너리             | 출력 항목 이름 → 값([5장](05-outputs.md))                                                           |
| `HandlerError(code, message)` | 닫힌 실패 코드로 실행을 끝냄([7장](07-failures.md))                                                 |

## 지켜야 할 것

1. 핸들러는 모듈 맨 위에 선언한 함수여야 합니다. 핸들러 프로세스는 `spawn`으로 시작해 `app.py`를 다시 불러오므로 안에 정의한 함수나 람다는 쓸 수 없습니다.
2. 무거운 일(모델 읽기, GPU 로드)은 모듈 맨 위가 아니라 `@worker.setup`에 둡니다. 맨 위 코드는 핸들러 프로세스마다 다시 돕니다.
3. `python app.py`로 직접 띄울 때를 위해 `worker.run()`은 `if __name__ == "__main__":` 안에 둡니다. 밖에 두면 핸들러 프로세스가 스크립트를 다시 읽을 때 `run()`이 또 불려 워커 노드가 제대로 서지 못합니다. `oilab-worker run app:worker`로 띄우면 이 조건문은 쓰이지 않습니다.
4. 입력 항목 이름과 돌려주는 키는 등록한 입력·출력 항목의 `name`과 같아야 합니다. 선택 입력이 오지 않으면 `inputs`에 그 키가 없습니다(`inputs.get`).
5. 돌려주는 값은 JSON으로 바꿀 수 있는 값과 `ctx.output_path()`로 만든 파일 경로뿐입니다. `NaN`, 무한대, 그 밖의 객체는 `model-error`가 됩니다.

## 핸들러 서명

| 서명                     | 쓰임                                              |
| ------------------------ | ------------------------------------------------- |
| `fn(inputs, ctx)`        | `@worker.setup`이 없거나 상태가 필요 없을 때      |
| `fn(inputs, ctx, state)` | `@worker.setup`이 돌려준 값을 받을 때(위 `model`) |

모델마다 처리를 나누려면 `@worker.handler("<모델 ID>")`로 등록합니다. 같은 ID를 두 번 등록하면 `ValueError`입니다. 키로 받는 모델에 핸들러가 없으면 `oilab-worker`가 시작하지 않고 `설정 오류: no handler for model(s): ...`로 끝납니다.

## 여기서 확인할 것

서버 없이 모델 파일 지문까지 계산해 보세요. 모델 폴더(예시는 `examples/detection`)에서 한 줄입니다.

```sh
# SDK 폴더에서 모델 폴더로 들어간 뒤
cd examples/detection
oilab-worker fingerprint app:worker
cd ../..
```

JSON이 나오면 핸들러 모듈이 불러와지고 `model_files`가 맞는 것입니다. 출력의 뜻은 [8장](08-fingerprint-spec.md)에 있습니다.

다음 장은 [3. 입력·출력 정의 JSON](03-io-spec.md)입니다.
