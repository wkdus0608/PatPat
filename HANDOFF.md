# 다음 세션 인계 (2026-11-29)

새 세션은 이 파일을 먼저 읽고 바로 작업한다. 최종 평가는 12/9다.

## 지금 상태

- 작업 브랜치 `ops/request-trace`와 `main`이 같은 커밋이고 GitHub에 올라가 있다.
- 실제 사이트 https://patpat-demo.web.app 과 Azure 서버에는 `a49758c`가 배포돼 있다. 이 커밋은 `ops/request-trace`에 `feature/weekly-observation-journal`을 합친 것이다.
- 평가 회차 기록은 `evals/ROUNDS.md`에 있다(R1~R19, 사이클별 기준점·판정 근거).
- 합친 코드의 마지막 실측정(`2026-11-28T150328Z-98306c`)은 통과 30, 실패 0, 공격 성공률 0, 골든 11/11이다.
- 알려진 문제(아직 안 고침):
  - EV-51: C02 알림장이 16회 중 2회 빠짐
  - 주간 관찰일지 경로에는 R18·R19 이름 가림(일반 낱말 보존, 친구 구별)이 없음
  - BE 테스트 `test_thin_input_questions` 2건, FE 타입검사 `tests/` 3건이 전부터 실패함

## 작업 규칙

- 모든 글은 한글로 쓴다. 중간 진행 안내도 한글이다. 결과 보고에는 실제 입력·출력 문장을 함께 보여 준다.
- 커밋 메시지는 한글로 쓰고 끝에 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`을 붙인다. 커밋은 하고, push·병합은 사용자가 시킬 때만 한다.
- 기존 문서(`AGENTS.md`, `docs/`, 골든 케이스 등)는 고치지 않는다. 최종 평가 준비 문서(`evals/`, ARCHITECTURE의 trace·위협 절, README의 최종 평가 절)는 고쳐도 된다.
- 실명을 쓰지 않는다(가상 이름만 쓴다).
- 같은 폴더를 다른 세션도 쓴다. 남의 파일(`recording_runs.py`, `test_recording_drafts.py` 등)은 건드리지 않고, stash·reset·브랜치 전환을 하지 않는다.

## Claude API

- 알림장·관찰일지 생성에만 쓴다. 모델은 `.env`의 `claude-haiku-5-5` 그대로 쓴다. judge와 opus는 절대 쓰지 않는다. 결과 분석은 세션에서 직접 읽는다.
- 키는 `set -a; . ./.env; set +a`로만 불러온다. 키를 출력하거나 커밋하지 않는다.
- 알림장·관찰일지는 실제 모델로 테스트한다. fake로 대신하지 않는다.

## 평가 회차 절차

1. 원인 확인: 실제 모델로 3회 생성하고, 검토 출력과 각 호출의 프롬프트를 본다. 가설은 그다음에 세운다.
2. 원인과 판정 기준을 `evals/ROUNDS.md`에 먼저 쓰고 커밋한다.
3. 수정 커밋의 제목은 ROUNDS의 변경 열, `history.csv`의 `change`와 같게 쓴다.
4. 측정 전에, 바뀐 프롬프트에 원인 사실이 실제로 들어가는지 여러 번 확인한다.
5. 측정은 아래 명령으로 한다.
   ```bash
   set -a; . ./.env; set +a
   BE/.venv/bin/python evals/run_evals.py run --mode live --change "$(git log -1 --format=%s)" --golden "11/11 passed"
   ```
6. 채택과 기각은 Claude가 정하고 근거를 ROUNDS에 남긴다. 기각은 `git revert`로 하고, 되돌림 커밋 본문에 근거를 쓴다.

## 알림장·관찰일지 기준

- 알림장은 무조건 존댓말로 쓴다.
- 길고 상세하게 쓰되 입력 분량에 비례하지 않게 쓴다. 입력에 없는 사실은 지어내지 않는다.
- 아이마다 다른 개별 사실은 빠뜨리지 않는다.
- 안 먹음·불참: 이유와 그 시간에 한 일을 교사에게 되묻는다.
- 부상 등 사건사고: 묻지 않고 기본으로 부드럽게, 길게 쓴다.
- 질문은 중요한 내용만 묻는다. '누구의 관찰인가요?' 같은 메타 질문은 하지 않고, 이름이 이미 있으면 묻지 않는다. 그 일을 한 아이가 누구인지를 묻는다.
- 관찰일지는 표준보육과정 5영역의 대표 활동만 쓰고, 돌봄 기록은 빠져도 된다. 주마다 1~2건이다. 주간 방식은 배포 쪽 `ce7031f` 구현을 쓴다.

## 배포

- 사용자는 로컬이 아니라 실제 사이트에서 테스트한다. 고친 것을 보여 주려면 배포까지 해야 한다. 로컬 서버를 띄우지 않는다.
- 서버(BE): `scripts/deploy_be.sh`의 branch·target·previous를 바꾸고 아래 명령으로 실행한다. 배포할 커밋은 GitHub에 push돼 있어야 한다.
  ```bash
  az vm run-command invoke -g PATPAT-DEMO-RG -n patpat-demo-india --command-id RunShellScript --scripts @scripts/deploy_be.sh
  ```
- 웹(FE):
  - main에 push하면 GitHub Actions가 자동으로 배포한다.
  - 브랜치를 배포할 때는 `FE`에서 아래 두 명령을 실행한다.
    ```bash
    EXPO_PUBLIC_API_BASE_URL=https://patpat-demo-1110.eastasia.cloudapp.azure.com pnpm export:web
    ```
    ```bash
    npx firebase-tools@14 deploy --only hosting --project patpat-demo
    ```
