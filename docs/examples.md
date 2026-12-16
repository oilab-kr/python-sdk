# 예제 따라 하기

`examples/` 아래 세 예제(`detection`, `table-regression`, `types`)는 실제 모델 없이 정해진 계산으로 결과를 흉내 내며, 이 문서에서는 표 회귀와 탐지 예제를 따라갑니다. 등록할 입출력 항목과 핸들러가 어떻게 짝을 이루는지, 지문과 파일 입출력이 어떤 모양인지 보는 데 쓰세요. 자기 모델로 바꿀 때는 계산 부분만 바꾸고 항목 이름은 등록할 이름과 맞춥니다.

먼저 [설치](../README.md#설치)를 마치고 저장소를 받아 둡니다.

```sh
git clone https://github.com/oilab-kr/python-sdk
cd python-sdk/examples/table-regression
```

## 표 회귀(table-regression)

표 한 장을 받아 숫자 하나를 내는 예시 회귀 모델입니다. 가중치는 `model/coefficients.json`에 적힌 고정 선형식입니다.

| 방향 | 항목                  | 타입     | 비고                                    |
| ---- | --------------------- | -------- | --------------------------------------- |
| 입력 | `samples`             | `table`  | 값으로 오거나 CSV 파일(`text/csv`)로 옴 |
| 입력 | `samples.temperature` | `number` | 표의 열                                 |
| 입력 | `samples.moisture`    | `number` | 표의 열                                 |
| 출력 | `brix`                | `number` | 행마다 예측한 값의 평균                 |
| 출력 | `rows`                | `number` | 행 수                                   |

- 표가 값으로 오면 `Table.rows`(숫자), CSV로 오면 `InputFile.rows`(문자열)로 읽힙니다. 핸들러는 둘 다 `float()`로 바꿔 읽고, CSV는 플랫폼이 내용을 읽지 않으므로 빠진 셀·`NaN`·범위·행 수를 `cell()`이 확인합니다(`examples/table-regression/app.py`).
- 빈 표, 범위 밖 값, 100행을 넘는 표는 `unsupported-input`, 열이나 셀이 빠졌거나 숫자가 아닌 값(`NaN` 포함)이 있으면 `input-unreadable`로 끝냅니다.

### 연결 전에 핸들러만 테스트

핸들러는 보통 함수라서 직접 부를 수 있습니다. 예제 폴더에 `check.py`를 두고 실행하세요.

```python
# check.py
from oilab import Table

from app import load, predict


class Ctx:  # 이 핸들러가 쓰는 ctx.progress만 흉내 냄
    def progress(self, value):
        pass


print(predict({"samples": Table(rows=[{"temperature": 20, "moisture": 0.1}])}, Ctx(), load()))
```

```sh
python check.py
# {'brix': 11.1, 'rows': 1}
```

- 8.5 + 0.15 × 20 − 4.0 × 0.1 = 11.1입니다. 가중치 파일을 바꾸면 값도 바뀝니다.
- 이 테스트는 SDK의 받기·업로드·보고를 거치지 않습니다. 프로세스 분리, 지문 대조, API의 결과 검사는 실제 연결에서 확인합니다.

### 지문

```sh
oilab-worker fingerprint app:worker
```

`model/coefficients.json` 한 행과 지문이 나옵니다. 파일을 한 글자만 바꿔도 행의 `sha256`과 `fingerprint`가 바뀝니다.

## 탐지(detection)

PNG 이미지를 받아 상자, 라벨 점수, 개수, 표시 이미지를 내는 예시 탐지 모델입니다. 실제 신경망은 없고 이미지의 SHA-256으로 값을 정하므로 같은 이미지는 늘 같은 결과를 냅니다.

| 방향 | 항목        | 타입          | 비고                                                   |
| ---- | ----------- | ------------- | ------------------------------------------------------ |
| 입력 | `image`     | `image`       | `image/png`                                            |
| 입력 | `min_score` | `number`      | 선택. 없으면 `model/detector.json`의 `minScore`        |
| 출력 | `objects`   | `box`         | `xyxy` 형식, 0~1 비율 좌표                             |
| 출력 | `labels`    | `label-score` | 라벨마다 점수, 높은 순                                 |
| 출력 | `count`     | `number`      | `objects`의 개수                                       |
| 출력 | `overlay`   | `image`       | `image/png`. 예시 모델이라 입력 이미지를 그대로 돌려줌 |

- `image`는 `InputFile`로 옵니다. PNG 헤더가 아니면 `input-unreadable`, 가로나 세로가 2픽셀 미만이면 `unsupported-input`으로 끝냅니다.
- 결과 이미지는 `ctx.output_path("overlay", ".png")`에 쓰고 그 경로를 돌려줍니다. SDK가 파일 저장소에 업로드한 뒤 완료를 보고합니다.
- 라벨 목록(`leaf`, `fruit`, `spot`)은 `model/detector.json`에 있습니다. 등록할 때 `objects`·`labels` 항목의 허용 라벨을 이 목록과 같게 두세요.

## 실제 연결

모델 처리 권한이 있는 서비스 키를 준비하고 예제 폴더에서 실행합니다.

1. `oilab-worker fingerprint app:worker`의 `weightFingerprints`와 위 항목 표로 모델을 등록하고 게시합니다([CLI](cli.md#등록)).
2. 키 파일 경로를 환경변수로 지정합니다([서비스 키와 설정](configuration.md)).
3. `oilab-worker test app:worker`가 모델마다 「정상」을 내는지 확인합니다.
4. `oilab-worker once app:worker`를 띄워 둔 채 포털이나 `oilab research-model run create`(플랫폼 CLI는 배포 준비 중)로 실행을 하나 요청합니다. 처리가 끝나면 실행 ID를 내고 종료합니다.
5. `oilab research-model run show <실행 ID> --json`에서 상태가 `succeeded`이고 보고된 지문이 고정한 지문과 같은지 확인합니다.
