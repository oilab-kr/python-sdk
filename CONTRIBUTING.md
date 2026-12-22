# 기여 안내

이슈와 풀 리퀘스트(PR)를 받습니다. 영어로 써도 됩니다.

## 이슈

- 버그는 SDK 버전(`oilab-worker --version`), Python 버전, 운영체제, 재현 순서, 기대한 동작과 실제 동작을 적어 주세요.
- 로그나 설정을 붙일 때 발급받은 키, 서명된 주소, 입력 파일 내용, 개인정보를 지우세요.
- 보안 문제는 이슈로 올리지 말고 [SECURITY.md](SECURITY.md)의 방법으로 알려 주세요.
- 새 기능이나 동작을 바꾸는 제안은 PR 전에 이슈로 먼저 의견을 나누면 헛수고를 줄일 수 있습니다.

## 개발 환경

Python 3.10 이상과 [uv](https://docs.astral.sh/uv/)가 필요합니다. 전체 테스트는 Linux에서 실행합니다. 핸들러 프로세스 정리를 `/proc`으로 확인하는 테스트가 있습니다.

```sh
git clone https://github.com/oilab-kr/python-sdk
cd python-sdk || exit 1
uv run --frozen pytest                       # 기본 Python
uv run --frozen --python 3.10 pytest         # 지원하는 가장 낮은 버전
uv run --frozen --python 3.14 pytest         # 지원하는 가장 높은 버전
```

- 테스트는 가짜 API로 돌며 실제 OILAB에 연결하지 않습니다. 비밀값도 필요 없습니다.
- 의존 패키지를 바꾸면 `uv lock`으로 `uv.lock`을 갱신해 함께 올려 주세요.
- 새 동작에는 테스트를 함께 넣어 주세요. 기대값은 문서에서 가져오고, 구현이 내는 값을 그대로 옮겨 적지 마세요.

## 직접 고치지 않는 파일

다음 파일은 OILAB 서버와 값을 맞추기 위해 유지관리자가 갱신합니다. PR에서 고치지 말고, 바꿔야 할 이유를 이슈로 알려 주세요.

- `tests/vectors.json`: 정규화 JSON과 모델 지문의 대조 값
- `src/oilab/research-model-spec.schema.json`: 등록명세 스키마

## 풀 리퀘스트

1. 저장소를 포크하고 `main`에서 가지를 만듭니다.
2. 한 PR에는 한 가지 일만 담습니다.
3. 변경한 동작에 맞춰 README와 `docs/`도 고칩니다.
4. `uv run --frozen pytest`가 통과하는지 확인한 뒤 PR을 엽니다.
   - Linux에서는 Python 3.10과 3.14로 전체 테스트를 실행합니다.
   - Windows에서는 Python 3.14로 서비스, CLI, 정규화, 빠른 시작(`tests/test_quickstart.py`), 핸들러 취소와 실행 기한을 테스트합니다. Windows PowerShell 5.1에서 SDK 문서의 PowerShell 코드 블록 문법을 검사합니다. `uv`가 관리하는 Python으로 만든 가상환경을 활성화한 뒤 해당 환경의 `python`이 실행되고 `OILAB_API_URL`과 `OILAB_SERVICE_KEY_FILE`이 전달되는지 확인합니다. `curl.exe` 실행도 확인합니다.
   - 두 운영체제 모두 Python 3.14로 임시 장비에 서비스를 등록해 기동과 인증, 중지, 삭제를 확인합니다.
5. 무엇을 왜 바꿨는지 PR 설명에 적습니다.

채택 여부와 병합 방식은 유지관리자가 정합니다.

기여한 내용은 이 저장소와 같은 [Apache License 2.0](LICENSE)으로 제공됩니다.

## 행동 기준

서로 존중해 주세요. 사람이 아니라 코드와 내용을 논의하고, 괴롭힘과 차별 발언은 받지 않습니다. 어긋나는 글은 유지관리자가 숨기거나 지울 수 있고 반복하면 참여를 막을 수 있습니다.
