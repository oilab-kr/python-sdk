# 6. Python이 아닌 모델

R, Julia, C++ 실행 파일, 셸 스크립트처럼 Python 함수로 감싸기 어려운 모델은 프로그램으로 등록합니다. 워커 노드는 실행마다 이 프로그램을 한 번 띄우고 입력을 JSON 파일로, 결과를 JSON 파일로 주고받습니다. 파일 내려받기·업로드, 임대 연장, 보고는 핸들러와 같게 SDK가 합니다.

## 등록

```python file=examples/table-regression/command_app.py
"""The same model registered as a command: the worker starts predict.py for every run and does the rest.

Run from this folder:  OILAB_API_URL=https://api.oilab.kr OILAB_SERVICE_KEY_FILE=… oilab-worker run command_app:worker
For R, Julia or C++ put the program in the list instead: ["Rscript", "predict.R"].
"""

import sys

from oilab import Worker

worker = Worker(model_files=["model/coefficients.json"])
worker.command(None, [sys.executable, "predict.py"])

if __name__ == "__main__":
    worker.run()
```

코드 첫머리의 `Run from this folder:` 줄은 Linux 표기입니다. Windows PowerShell에서는 [10장](10-connect.md#키와-환경변수)처럼 두 환경변수를 설정한 뒤 `oilab-worker run command_app:worker`를 실행합니다.

- `worker.command(모델 ID 또는 None, 인수 목록)`입니다. `None`이면 이 키로 받는 모든 모델에 씁니다.
- 프로그램은 워커 노드를 띄운 폴더(`base_dir`)에서 시작합니다. 같은 모델에 핸들러와 명령을 함께 등록할 수 없습니다.
- 코드가 바뀌면 지문이 바뀌게 하려면 `model_files`에 프로그램 파일(`predict.py`, `predict.R` 등)도 넣으세요([8장](08-fingerprint-spec.md)).
- R이라면 `["Rscript", "predict.R"]`, 실행 파일이라면 `["./predict"]`처럼 적습니다.
- Windows에서는 실행 파일을 `[r".\predict.exe"]`처럼 확장자까지 적습니다. `Rscript`가 PATH에 없으면 `Rscript.exe`의 전체 경로를 적습니다.
- Windows에서 셸 스크립트(`.sh`)는 바로 실행되지 않습니다. PowerShell 스크립트는 `["powershell.exe", "-NoProfile", "-ExecutionPolicy", "RemoteSigned", "-File", "predict.ps1"]`로 부릅니다.

## 프로그램이 받는 것

| 환경변수            | 뜻                         |
| ------------------- | -------------------------- |
| `OILAB_INPUT_JSON`  | 읽을 입력 JSON 파일의 경로 |
| `OILAB_OUTPUT_JSON` | 결과를 쓸 JSON 파일의 경로 |
| `OILAB_OUTPUT_DIR`  | 결과 파일을 둘 폴더        |

외부 프로그램은 워커 노드의 환경변수를 그대로 받습니다. 다만 SDK는 [서비스 키](10-connect.md#키와-환경변수)의 값과 경로를 담은 `OILAB_SERVICE_KEY`와 `OILAB_SERVICE_KEY_FILE`을 제외합니다.

## 입력 JSON

항목 이름 → 값입니다. 숫자·글·참거짓·라벨·행 목록은 [4장](04-inputs.md)의 JSON 값 그대로입니다. 파일은 객체로 바뀝니다.

| 값                                                         | 꼴                                             |
| ---------------------------------------------------------- | ---------------------------------------------- |
| 파일(`image`·`file`·CSV로 온 `table`·파일로 온 `spectrum`) | `{"path", "sha256", "mediaType", "name"}`      |
| 행 목록으로 온 `table`                                     | 행의 목록 그대로(핸들러의 `Table.rows`와 같음) |
| 보내지 않은 선택 항목                                      | 키가 없음                                      |

탐지 예시의 입력입니다. `path`는 이 실행의 임시 폴더 안이고 실행마다 달라집니다.

```json file=examples/json/detection/oilab-input.json
{
  "image": {
    "path": "/work/in/image/leaf.png",
    "sha256": "bc9854f99dbe38c18f0ae3d55ad8fc7583c03b645fdc7be1ee68524a2888871e",
    "mediaType": "image/png",
    "name": "leaf.png"
  },
  "min_score": 0.6
}
```

표를 CSV 파일로 받을 때입니다. 셀은 모두 글이므로 숫자로 바꿔 읽으세요.

```json file=examples/json/table-regression/oilab-input-csv.json
{
  "samples": {
    "path": "/work/in/samples/samples.csv",
    "sha256": "c106d85748e6b48c438d44659ce7bd25368bb68ea7c3a25859640d17f6920525",
    "mediaType": "text/csv",
    "name": "samples.csv"
  }
}
```

표를 행 목록으로 받을 때는 `examples/json/table-regression/input.json`과 꼴이 같습니다.

```json file=examples/json/table-regression/input.json
{
  "samples": [
    { "temperature": 20, "moisture": 0.1 },
    { "temperature": 24, "moisture": 0.2 }
  ]
}
```

## 프로그램

```python file=examples/table-regression/predict.py
"""The same regression as app.py, as a program the worker starts: any language works, only the files below matter.

The worker sets OILAB_INPUT_JSON (read), OILAB_OUTPUT_JSON (write) and OILAB_OUTPUT_DIR (result files). Exit 0 on success.
"""

import csv
import json
import math
import os
import sys
from pathlib import Path

model = json.loads(Path("model/coefficients.json").read_text(encoding="utf-8"))
inputs = json.loads(Path(os.environ["OILAB_INPUT_JSON"]).read_text(encoding="utf-8"))
samples = inputs["samples"]
if isinstance(samples, dict):
    # A table sent as a CSV file arrives as {"path", "sha256", "mediaType", "name"}; its cells are text.
    with open(samples["path"], newline="", encoding="utf-8-sig") as handle:
        samples = list(csv.DictReader(handle))
if not samples:
    sys.exit("empty table")
RANGES = {"temperature": (-20.0, 60.0), "moisture": (0.0, 1.0)}  # allowed.min and allowed.max of the columns


def cell(row, column):
    # A CSV cell may be missing (None) or not a number; any exit other than 0 reaches the platform as model-error.
    try:
        value = float(row[column])
    except (KeyError, TypeError, ValueError):
        sys.exit("a sample is missing a column or is not a number")
    low, high = RANGES[column]
    if not (math.isfinite(value) and low <= value <= high):
        sys.exit("a sample is not a finite number inside its range")
    return value


if len(samples) > 100:
    sys.exit("too many rows")
predictions = [
    model["intercept"] + sum(weight * cell(row, column) for column, weight in model["weights"].items())
    for row in samples
]
result = {"brix": round(sum(predictions) / len(predictions), 4), "rows": len(samples)}
Path(os.environ["OILAB_OUTPUT_JSON"]).write_text(json.dumps(result), encoding="utf-8")
```

## 출력 JSON

항목 이름 → 값입니다. 파일 결과는 `OILAB_OUTPUT_DIR` 안에 쓰고 JSON에는 `{"file": "<파일 이름>", "mediaType": "<형식>"}`로 적습니다. `mediaType`은 이름의 확장자로 알 수 있으면 생략합니다. 아래는 탐지 예시의 출력이며 `overlay.png`를 출력 폴더에 썼다는 뜻입니다.

```json file=examples/json/detection/oilab-output.json
{
  "objects": [
    { "label": "fruit", "x1": 0.16, "y1": 0.14, "x2": 0.46, "y2": 0.44 },
    { "label": "spot", "x1": 0.27, "y1": 0.14, "x2": 0.57, "y2": 0.44 }
  ],
  "labels": [
    { "label": "fruit", "score": 0.875 },
    { "label": "spot", "score": 0.75 },
    { "label": "leaf", "score": 0.5312 }
  ],
  "count": 2,
  "overlay": { "file": "overlay.png", "mediaType": "image/png" }
}
```

| 종류         | 프로그램이 쓰는 것                           | 워커 노드가 보고하는 것              |
| ------------ | -------------------------------------------- | ------------------------------------ |
| 숫자·글·목록 | JSON 값 그대로                               | 같은 값                              |
| 파일         | `{"file": "overlay.png"}`와 출력 폴더의 파일 | `{"fileId": "...", "sha256": "..."}` |

Windows PowerShell 5.1 스크립트가 `>`나 `Out-File`로 결과를 쓰면 UTF-16이 되어 `model-error`입니다. `[IO.File]::WriteAllText($env:OILAB_OUTPUT_JSON, $json)`으로 BOM 없는 UTF-8을 씁니다.

표 회귀 예시는 `{"brix": 11.2, "rows": 2}`를 쓰면 되고 `examples/json/table-regression/output.json`과 같습니다.

## 끝내는 규칙

- 종료 코드 0이 성공입니다. 0이 아니면 `model-error`로 실패 보고합니다. 결과 JSON을 써 놓았어도 같습니다.
- `OILAB_OUTPUT_JSON`이 없거나 JSON 객체가 아니면 `model-error`입니다.
- 실패 이유는 표준 오류로 내면 기관 서버의 워커 노드 로그에 남습니다. 플랫폼으로는 가지 않습니다. 실패 코드를 선택해 보내는 것은 Python 핸들러만 합니다([7장](07-failures.md)).
- 실행이 취소되면 워커 노드가 프로그램에 종료 신호를 보내고 끝나기를 기다립니다. 종료 신호를 받으면 바로 멈추게 하세요. Windows에서는 종료 신호 없이 프로그램을 바로 강제 종료합니다.

다음 장은 [7. 실패와 코드](07-failures.md)입니다.
