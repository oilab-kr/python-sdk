# OILAB SDK: 모델을 붙이는 코딩 에이전트용 규칙

이 파일은 이 SDK(`oilab`)로 기관의 모델을 OILAB 워커 노드에 붙이는 코딩 에이전트가 따릅니다.

## 순서

명령은 SDK 폴더(이 파일이 있는 폴더)에서 실행합니다. `oilab-worker` 명령만 모델 폴더(`model_files`의 경로가 그 기준, 예시는 `examples/detection`)에서 실행합니다. 플랫폼 CLI `oilab`(`oilab research-model …`)은 아직 기관 개발자에게 배포하지 않았습니다(배포 준비 중). CLI 명령은 배포된 뒤의 모양이고 지금은 OILAB 운영자가 실행하므로, 에이전트는 CLI를 설치하려 하지 말고 SDK와 아래의 형식 검사를 씁니다. CLI가 생기면 출력은 `--json`을 붙여 읽습니다. 설치는 [1장](docs/guide/01-install.md)에 있습니다.

1. 모델의 입력과 출력을 한 줄씩 적습니다: 이름, 타입, 필수 여부. 이름은 영문 소문자·숫자·`_`(칼럼은 `표.칼럼`).
2. 입력·출력 정의 JSON을 씁니다([3장](docs/guide/03-io-spec.md)). 타입별 필수 칸은 표에 있습니다. 모르면 `examples/json/types/io.json`을 베낍니다. 파일 항목의 `formats`는 [지금 실행할 수 있는 형식](docs/guide/03-io-spec.md#지금-실행할-수-있는-파일-형식)만 씁니다.
3. 핸들러를 씁니다([2장](docs/guide/02-handler.md)). 모델 읽기는 `@worker.setup`에, 입력 읽기는 [4장](docs/guide/04-inputs.md), 결과는 [5장](docs/guide/05-outputs.md)을 따릅니다.
4. 시험을 씁니다([9장](docs/guide/09-local-test.md)): 핸들러 직접 호출 하나, `tests/support.py`와 `tests/fake_api.py`로 전체 흐름 하나, 실패 코드마다 하나, CSV의 빠진 셀·`NaN`·범위 밖 값 같은 잘못된 파일 하나씩.
5. 등록명세를 씁니다([8장](docs/guide/08-fingerprint-spec.md)): 위 2번의 항목, 예시, 기준 세트, 나머지 칸. 지문(`weightFingerprints`)은 아직 비웁니다.
6. 지문을 냅니다: 모델 폴더에서 `oilab-worker fingerprint app:worker`. 출력의 `weightFingerprints`를 명세에 붙입니다.
7. 최종 명세를 검사합니다: 지금은 편집기용 JSON Schema로 형식을 봅니다([3장](docs/guide/03-io-spec.md#지금-할-수-있는-형식-검사)). CLI가 배포되면 `oilab research-model spec check <명세 파일> --json`의 `ok`가 `true`(종료 코드 0)일 때까지 고칩니다. `model_files`에 든 파일을 바꾸면 지문이 바뀌므로 6번부터 다시 합니다.
8. 여기서 멈추고 사람에게 넘깁니다: 명세 파일, 예시 입력 파일, 필요하면 시험용 입력·출력 Schema 초안(운영자가 실행 버전을 만든 뒤 `version show --json`의 `jsonSchema`가 정본이므로 그것으로 대조하게 합니다). 키 발급, 모델 등록, 예시 파일 업로드, 게시, 연결은 OILAB 운영자와 사람이 합니다([10장](docs/guide/10-connect.md)).

## 규칙

- 핸들러는 모듈 맨 위의 함수입니다(`fn(inputs, ctx)` 또는 `fn(inputs, ctx, state)`). 안쪽 함수와 람다는 안 됩니다.
- 무거운 일은 `@worker.setup`에 둡니다. `worker.run()`은 `if __name__ == "__main__":` 안에만 둡니다.
- `inputs`의 키와 돌려주는 키는 정의 JSON의 `name`과 같아야 합니다. 정의에 없는 키를 돌려주지 않습니다. 필수 출력은 모두 돌려줍니다.
- 선택 입력은 `inputs.get()`으로 읽습니다. 표는 `.rows`(행 딕셔너리 목록)로 읽고 파일은 `InputFile.path`로 읽습니다.
- 행 목록 값은 플랫폼이 정의대로 검사하지만 CSV 파일·스펙트럼 파일의 내용은 읽지 않습니다. 모델이 직접 확인합니다: 필수 칼럼·셀(빠진 셀은 `None`), 숫자 칼럼의 `float()` 변환과 `math.isfinite()`, `allowed` 범위, 행 수와 밴드 수. 읽을 수 없으면 `input-unreadable`, 읽을 수 있으나 다루지 않으면 `unsupported-input`입니다.
- 결과 파일은 `ctx.output_path(항목, 확장자, media_type=...)`가 준 경로에만 씁니다. 파일 항목에는 그 경로를 돌려줍니다.
- 돌려줄 값은 JSON 값과 그 경로뿐입니다. numpy 타입은 `float()`·`int()`·`.tolist()`로 바꾸고, 바꾼 뒤에도 `math.isfinite()`로 `NaN`·무한대를 걸러 오류 코드로 끝냅니다(`float("nan")`은 여전히 NaN입니다).
- 실패는 `HandlerError(code, message)`로만 냅니다. 코드는 `input-unreadable`, `unsupported-input`, `resource-exhausted`, `model-error` 넷뿐입니다([7장](docs/guide/07-failures.md)). `summary`에는 입력 값·경로를 넣지 않습니다.
- 지문에 넣을 파일은 `Worker(model_files=[...])`에 모두 적습니다. 지문은 `oilab.fingerprint.model_fingerprint`로만 계산합니다(`json.dumps`로 직접 만들면 한글 경로에서 달라집니다). `model_files`에 든 파일(가중치, 모델 설정, 결과에 영향을 주는 코드)을 바꾸면 지문이 바뀌므로 명세를 다시 만들어 새 실행 버전으로 등록하게 합니다. 목록에 없는 파일은 바꿔도 지문이 그대로입니다.
- Python이 아닌 프로그램은 `worker.command(None, [argv...])`와 `OILAB_INPUT_JSON`·`OILAB_OUTPUT_JSON`으로 붙입니다([6장](docs/guide/06-non-python.md)).
- 기대값은 모델이 낸 값을 베끼지 말고 손으로 계산하거나 명세에서 가져옵니다. 부정 대조(범위 밖, 잘못된 파일)를 함께 둡니다. 테스트를 건너뛰거나 약하게 만들지 않습니다. 가짜 API는 출력이 딕셔너리인지만 보므로 값은 입력·출력 Schema로 따로 검사합니다.
- `spec check`는 `formats`의 값, `resultStorage`의 조합, 예시 값의 범위를 보지 않습니다. `resultStorage`는 `all`만 지금 실행되고, `runScope.kind`는 세 값이 모두 실행되지만 대상 밖의 사람은 403으로 거부됩니다. 대상 범위·보관 조건을 좁혀야 하면 임의로 정하지 말고 운영자에게 알립니다([3장](docs/guide/03-io-spec.md#등록할-수-있는-값과-지금-실행되는-조합)).
- 입력·출력 값의 규칙은 실행 버전의 `jsonSchema`가 정본이고, `spec check`는 명세의 형식만 봅니다. 문서와 다르면 플랫폼 쪽을 따르고 사람에게 알립니다.

## 하지 않는 것

- 서비스 키, 토큰, 비밀번호, 환경변수 값을 코드·로그·테스트·커밋·대화에 적지 않습니다. SDK와 CLI는 `OILAB_SERVICE_KEY_FILE`(JSON 파일 경로)과 `OILAB_SERVICE_KEY`(키 값) 중 하나만 받습니다. 두 변수를 함께 설정하면 요청을 보내지 않습니다.
- 실제 기관 이름, 연락처, 입력 자료, 응답 원문을 저장소나 예시에 넣지 않습니다. 예시는 지어낸 값으로 씁니다. 입력을 복사해 남기거나 로그에 입력 값·경로를 적지 않습니다(명세의 `institutionDeletion`과 어긋납니다).
- 워커 노드에서 OILAB API와 파일 저장소 밖으로 나가는 호출을 만들지 않습니다. OILAB API 주소는 `https://api.oilab.kr`(방화벽에는 호스트 `api.oilab.kr`)이고 파일 저장소 주소는 개발 안내와 함께 전달됩니다. 평문 HTTP 주소를 쓰지 않습니다.
- 비공개 부품(`oilab._api`, `worker._api`)은 시험 밖에서 쓰지 않습니다. `tests/vectors.json`을 손으로 고치지 않습니다.
- 서버에 연결하는 명령(`oilab-worker test`·`once`·`run`, `oilab research-model create`·`publish`)을 사람 승인 없이 부르지 않습니다.

## 확인 명령

```sh
# SDK 폴더에서
pytest                                                                  # 이 SDK의 시험과 예시 시험
# 형식 검사는 3장의 Python 코드(jsonschema), `oilab research-model spec check`는 CLI 배포 준비 중
# 모델 폴더에서
oilab-worker fingerprint app:worker                                     # 서버 없이 지문
```

문서 목록은 [llms.txt](llms.txt)에 있습니다.
