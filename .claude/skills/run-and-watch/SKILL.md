---
name: run-and-watch
description: 백그라운드 명령을 실행하고 loop + ralph-loop으로 모니터링 및 자동 복구하는 범용 스킬
argument-hint: "<command>" --check "<status-cmd>" [--require file1,file2,...] [--interval 10m] [--ralph "<recovery-prompt>"] [--max-retries 5] [--promise "DONE"]
disable-model-invocation: true
allowed-tools: Bash, Read, Edit, Write, Glob, Grep, CronCreate, CronDelete, Skill, Agent
---

# /run-and-watch — 장시간 작업 실행/모니터/자동복구

백그라운드 프로세스를 실행하고 주기적으로 상태를 확인하며, 실패 시 자동으로 디버깅 + 코드 수정 + 재실행하는 스킬.

## 인자 파싱

아래 인자를 `$ARGUMENTS`에서 파싱하라:

| 인자 | 필수 | 기본값 | 설명 |
|------|------|--------|------|
| `<command>` | O | - | 백그라운드 실행할 명령 (따옴표로 감싸기) |
| `--check "<cmd>"` | O | - | 상태 확인 명령 (/loop에서 실행) |
| `--require file1,file2` | X | 없음 | 실행 전 필수 파일/디렉토리 존재 확인 (쉼표 구분) |
| `--interval Nm` | X | 10m | /loop 주기 |
| `--ralph "<prompt>"` | X | 없음 | ralph-loop 복구 프롬프트 (없으면 ralph 미설정) |
| `--ralph-file path` | X | 없음 | ralph-loop 프롬프트를 파일에서 읽기 |
| `--max-retries N` | X | 5 | ralph-loop 최대 반복 횟수 |
| `--promise "TEXT"` | X | 없음 | ralph-loop 완료 조건 promise |

인자가 부족하면 사용법을 출력하고 중단하라.

## 실행 순서

### Phase 1: Preflight — 필수 파일 확인

`--require`에 지정된 파일/디렉토리가 모두 존재하는지 확인한다.

```
확인 대상: --require로 전달된 쉼표 구분 경로 목록
```

각 경로에 대해:
1. 파일이면 `test -f` 또는 Read로 존재 확인
2. 디렉토리면 `test -d`로 확인
3. glob 패턴이면 Glob으로 매치 확인 (예: `platforms/*.py`)

**하나라도 없으면:**
```
[preflight 실패]
  누락된 파일:
    - scrape_keyword.py
    - platforms/baemin.py

  이 파일들이 필요합니다. 먼저 생성하거나 확인하세요.
```
— 여기서 중단. 실행하지 않는다.

**모두 있으면:**
```
[preflight 통과] 필수 파일 4개 확인 완료
```

### Phase 2: Execute — 백그라운드 실행

1. 명령을 `Bash(run_in_background)`로 실행:
   ```
   <command> &
   ```
2. 실행 확인 메시지 출력

### Phase 3: Monitor — /loop 설정

1. `--check` 명령과 `--interval`로 CronCreate 호출:
   ```
   CronCreate(cron: "*/N * * * *", prompt: "<check-cmd>", recurring: true)
   ```
2. loop job ID를 기록하여 나중에 정리 가능하게 함

### Phase 4: Recovery — /ralph-loop 설정 (선택)

`--ralph` 또는 `--ralph-file`이 지정된 경우에만:

1. `--ralph-file`이 있으면 해당 파일을 Read로 읽어서 프롬프트로 사용
2. `--ralph`가 있으면 해당 문자열을 프롬프트로 사용
3. `/ralph-loop` 스킬을 호출:
   ```
   Skill(ralph-loop:ralph-loop, args: "<prompt>" --completion-promise "<promise>" --max-iterations <max-retries>)
   ```

### Phase 5: 즉시 상태 확인

설정 완료 후 `--check` 명령을 즉시 1회 실행하여 현재 상태를 보여준다.

## 완료 후 출력 형식

```
=== run-and-watch 설정 완료 ===
  명령: python -u scrape.py --keyword 핫도그
  상태 확인: python check_status.py (10분 간격, job: abc123)
  ralph-loop: 활성 (max 5회, promise: "DONE")
  필수 파일: 4개 확인 완료

현재 상태:
  <check 명령 출력>
```

## 사용 예시

```bash
# 기본: 실행 + 모니터링만
/run-and-watch "python -u train.py" --check "python check_train.py" --interval 5m

# 필수 파일 확인 + ralph-loop 포함
/run-and-watch "python -u scrape_keyword.py --keyword 핫도그 --top 10 > data/output.log 2>&1" \
  --check "python check_status.py" \
  --require "scrape_keyword.py,check_status.py,platforms/base.py,platforms/baemin.py,platforms/coupang_eats.py" \
  --ralph-file .claude/skills/collect-reviews/ralph-prompt.md \
  --max-retries 5 \
  --promise "COLLECTION COMPLETE"

# 인라인 ralph 프롬프트
/run-and-watch "npm run build" --check "curl -s localhost:3000/health" --interval 1m \
  --ralph "빌드 실패 시 에러를 분석하고 수정하라. 성공하면 DONE을 promise로 출력하라." \
  --promise "DONE" --max-retries 3
```

## 중단 방법

```bash
# loop 중단
CronDelete(job-id)

# ralph-loop 중단
/cancel-ralph

# 프로세스 중단
kill <PID> 또는 taskkill //PID <PID> //F
```
