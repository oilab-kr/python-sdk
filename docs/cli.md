# CLI

명령줄 도구는 두 가지입니다. 이 SDK에 든 `oilab-worker`는 워커 노드를 돌리고 OILAB 플랫폼 CLI `oilab`(배포 준비 중)은 모델 등록과 실행 요청·확인을 맡습니다. 둘 다 사용자에게 묻지 않고 돌며 결과는 표준 출력에, 로그와 오류는 표준 오류에 냅니다. 사람이 직접 부르든 스크립트나 에이전트가 도구로 부르든 같은 명령을 씁니다.

## oilab-worker

`app:worker`는 `모듈:변수` 형식이고 모듈은 현재 폴더에서 찾습니다. 생략하면 `app:worker`로 봅니다.

| 명령                                  | 하는 일                                                                                            | 표준 출력      |
| ------------------------------------- | -------------------------------------------------------------------------------------------------- | -------------- |
| `oilab-worker fingerprint app:worker` | 등록명세에 넣을 파일 행과 모델 지문 계산. 모델마다 `model_files`를 따로 줬다면 `--model <모델 ID>` | JSON 한 덩어리 |
| `oilab-worker test app:worker`        | 키, 키가 받는 모델, 모델마다 핸들러 짝·게시 여부·지문 일치                                         | 모델마다 한 줄 |
| `oilab-worker once app:worker`        | 대기 중인 실행 한 건을 받아 처리하고 종료                                                          | 처리한 실행 ID |
| `oilab-worker run app:worker`         | 실행을 계속 받아 처리(`concurrency`만큼 동시에)                                                    | 없음           |
| `oilab-worker --version`              | SDK 버전                                                                                           | 버전 번호      |

`fingerprint`는 서버에 연결하지 않습니다. `test`·`once`·`run`에는 [서비스 키](configuration.md#환경변수)가 필요합니다. [상시 실행](service.md)은 `oilab-worker service install --key-file <경로>`로 등록합니다.

### test의 출력

```text
<모델 ID>  정상
<모델 ID>  핸들러 없음, 모델 지문 다름
```

- 줄마다 모델 ID와 결과가 나옵니다. 문제가 있으면 「핸들러 없음」「게시된 실행 버전 없음」「모델 지문 다름」 가운데 해당하는 것을 쉼표로 이어 적습니다.
- 받을 모델이 없으면 「이 키로 받을 모델 없음」을 냅니다.
- 모든 모델이 정상일 때만 종료 코드 0으로 끝납니다. 아니면 표준 오류에 `점검 실패:` 줄을 남기고 종료 코드 1로 끝납니다.

### 종료 코드

| 코드 | 뜻                                                                                                                                |
| ---- | --------------------------------------------------------------------------------------------------------------------------------- |
| 0    | 성공. `test`는 모든 모델 정상, `once`는 한 건 처리, `run`은 종료 신호를 받아 처리 중인 실행을 마치고 끝남(시작하는 중에 받아도 0) |
| 1    | 설정 오류, 키 거부(401·403), API 오류, 연결 실패, 그 밖의 오류, `test`에서 문제가 있는 모델                                       |
| 2    | 사용법 오류(알 수 없는 명령·인자)                                                                                                 |
| 130  | `run` 밖의 명령이 Ctrl+C나 SIGTERM으로 멈춤                                                                                       |

종료 코드가 1이면 표준 오류의 마지막 줄은 다음 가운데 하나입니다.

| 줄                                                                        | 뜻                                                                                                                    |
| ------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| `설정 오류 [<코드>] <내용>`                                               | 서비스 키 설정 오류                                                                                                   |
| `처리할 수 있는 모델 없음 · 서비스 키 권한 확인 [403 FORBIDDEN]`          | 키에 모델 처리 권한이 없음                                                                                            |
| `설정 오류: <내용>`                                                       | 주소·키가 없음, 핸들러가 없는 모델, 지문을 낼 파일이 없음 등. 내용은 [오류와 문제 해결](troubleshooting.md#설정-오류) |
| `키 인증 실패: 키가 삭제되었거나 만료됨. 운영자에게 키 재발급 요청 필요`  | API가 401로 응답함                                                                                                    |
| `API 오류: <HTTP 상태> <오류 코드>`                                       | 그 밖의 API 거부. 응답에 오류 코드가 없으면(프록시의 502 등) `API 오류: 502`처럼 상태만 나옴                          |
| `연결 실패: <예외 이름>. API 주소, 방화벽, 프록시, 사설 CA 확인 필요`     | 다시 시도한 뒤에도 API에 닿지 않음                                                                                    |
| `점검 실패: 문제가 있는 모델 <n>개` / `점검 실패: 이 키로 받을 모델 없음` | `test`의 점검 결과. 모델별 결과는 표준 출력에 있음                                                                    |
| `오류: <예외 이름>`                                                       | 위 줄들에 들지 않는 예외. 바로 위에 traceback이 남음                                                                  |

- `oilab-worker`에는 `--json` 옵션이 없습니다. 기계가 읽을 값은 `fingerprint`의 JSON, `once`의 실행 ID, 그리고 종료 코드입니다.
- `run`·`once`의 진행 로그는 표준 오류에 시각·수준·문장 순서로 한 줄씩 남습니다. 입력 값, 파일 내용, 미리 서명한 주소는 로그에 남기지 않습니다.
- `run`은 SIGTERM이나 Ctrl+C를 받으면 새 일을 받지 않고 처리 중인 실행을 마친 뒤 끝납니다. 서비스 관리자(systemd 등)로 돌린다면 멈춤 제한 시간을 가장 긴 실행보다 길게 잡으세요.

## 플랫폼 CLI(oilab, 배포 준비 중)

모델 등록과 실행 요청·확인은 OILAB 플랫폼 CLI `oilab`의 `research-model` 명령으로 합니다. 이 CLI는 이 저장소에 들어 있지 않고 아직 기관 개발자에게 배포하지 않았습니다(배포 방식은 정해지는 대로 알립니다). 지금은 OILAB 운영자가 같은 명령을 실행하고, 기관 개발자는 이 SDK와 포털의 등록명세 편집기를 씁니다([설치](guide/01-install.md#플랫폼-cli는-배포-준비-중)). 아래는 플랫폼에 있는 명령의 모양입니다.

### 공통 규칙

- 사용자에게 묻지 않고 돕니다. 입력은 인자, JSON 문자열, `@파일`로만 받습니다.
- `--json`을 붙이면 결과를 표준 출력에 JSON 한 덩어리로 냅니다. 실패하면 표준 오류의 마지막 줄에 `{"error":{"code","status","message","requestId","exit"}}` 한 줄을 냅니다.
- 자동 실행에는 `OILAB_SERVICE_KEY_FILE`(JSON 파일 경로)과 `OILAB_SERVICE_KEY`(키 값) 중 하나만 설정하세요. 서비스 키로 할 수 있는 일은 OILAB의 권한 규칙이 정합니다. `oilab research-model worker whoami`로 처리할 수 있는 모델을 확인하세요.
- 사람의 권한으로 실행하려면 두 변수를 해제한 뒤 `oilab login`으로 로그인이 필요합니다. 서비스 키 인증이 실패해도 CLI가 로그인 계정으로 재시도하지 않습니다.
- `oilab guide --json`은 명령 목록, 위험도, 사람 승인 필요 여부, 오류 코드, 종료 코드를 기계가 읽을 수 있는 형식으로 냅니다.

| 종료 코드 | 뜻                                                                         |
| --------- | -------------------------------------------------------------------------- |
| 0         | 성공                                                                       |
| 1         | 요청 거부(입력 검증, 없는 대상, 상태 충돌) 또는 그 밖의 실패               |
| 2         | 사용법 오류, 서버 요청 없음                                                |
| 3         | 로그인 필요                                                                |
| 4         | 잠시 후 다시 시도(요청 수 한도, 다른 변경과 충돌, 서버가 기능을 열지 않음) |
| 5         | 서버 오류                                                                  |
| 6         | 권한 없음                                                                  |
| 7         | 서버 연결 실패                                                             |

### 등록

등록 권한이 있는 담당자가 합니다. 포털의 등록 화면은 준비 중입니다.

```sh
# 플랫폼 CLI(배포 준비 중): 지금은 OILAB 운영자가 실행합니다
oilab research-model create '{"programId":"<사업단 ID>","ownerOrganizationId":"<기관 ID>","name":"<모델 이름>"}'
oilab research-model spec save <모델 ID> @spec.json
oilab research-model version create @version.json
oilab research-model publish <모델 ID> <실행 버전 ID>
```

- `spec save`는 등록명세 본문(입출력 항목 목록, `oilab-worker fingerprint`의 `weightFingerprints` 등)을 저장합니다. 비어 있는 필수 필드는 오류의 `missing`에 나옵니다.
- `version create`는 실행 버전을 만들고 `publish`는 그 버전을 게시합니다. 게시한 실행 버전은 수정할 수 없습니다.
- `version show <실행 버전 ID>`는 입출력 항목과 검사용 JSON Schema를 보여 줍니다.
- `spec check <파일>`은 명세 본문만 서버 없이 검사하고, `spec schema`는 편집기용 JSON Schema를 내며, `spec file add`는 예시·기준 입력 파일을 올립니다.

### 실행 요청

실행 중계가 운영에서 열린 뒤에 쓸 수 있습니다. 그 전에는 `run create`가 503 `RESEARCH_MODEL_RUNS_OFF`로 거부되고 종료 코드 4로 끝납니다.

```sh
# 플랫폼 CLI(배포 준비 중): 지금은 OILAB 운영자가 실행합니다
oilab research-model run file upload <모델 ID> image ./leaf.png type=image/png --json
oilab research-model run create @run.json --json
```

```json
{
  "modelId": "<모델 ID>",
  "purpose": "try",
  "input": { "image": { "fileId": "<파일 ID>", "sha256": "<64자리 16진수>" } },
  "noticeVersion": "<고지 버전>"
}
```

- 파일 입력은 먼저 `run file upload`로 업로드하고 응답의 파일 ID와 SHA-256을 입력 값에 넣습니다.
- 실행 대상이 과제로 좁혀진 모델은 실행 JSON에 `projectId`가 필요하고, 파일 업로드에도 `projectId=<과제 ID>`를 줍니다. 대상 밖이면 403 `RESEARCH_MODEL_RUN_SCOPE_DENIED`이고 종료 코드 6으로 끝납니다.
- `purpose`는 `try`(체험)나 `general`(일반)입니다. 모델에서 그 단계의 권한이 있어야 합니다. 재현 확인(`reproduction`) 실행은 이 명령으로 요청하지 않고 플랫폼의 재실행 대조가 만듭니다.
- `noticeVersion`은 실행 전에 보여 준 고지의 버전이고 생략할 수 있습니다. 보내면 지금 판과 같아야 하고 다르면 400 `RESEARCH_MODEL_NOTICE_OUTDATED`입니다.
- `example run <모델 ID> <예시 ID>`는 게시한 예시 입력으로 체험 실행을 요청합니다. 과제 한정 모델이면 `--project=<과제 ID>`를 줍니다. `run create`와 `example run`의 `--idempotency-key=<값>`은 같은 키와 같은 요청이면 같은 실행을 돌려줍니다.

### 실행 확인

```sh
# 플랫폼 CLI(배포 준비 중): 지금은 OILAB 운영자가 실행합니다
oilab research-model run show <실행 ID> --json
oilab research-model runs modelId=<모델 ID> --json
oilab research-model run file download <실행 ID> <파일 ID> ./result.png
```

- `run show`는 상태, 고정한 모델 지문과 보고된 지문, 입출력 지문, 실패 이유(`failureCode`)를 보여 줍니다. 입력·결과 본문은 요청한 사람만 볼 수 있습니다.
- 상태가 `succeeded`·`failed`·`expired`·`cancelled` 가운데 하나가 되면 실행이 끝난 것입니다. 끝날 때까지 기다리려면 `run wait <실행 ID>`를 씁니다(성공 0, 실패·만료·취소 1, 시간 초과 4).
- `worker list`·`worker show`로 워커 노드와 마지막 접속 시각을 봅니다. 마지막 접속이 90초 안이면 연결된 상태입니다.
