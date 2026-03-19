---
name: collect-reviews
description: 배달앱(쿠팡이츠/배민) 키워드 기반 리뷰 자동 수집 — 사전 점검부터 수집 완료까지
argument-hint: <keyword> [--top N] [--max-reviews N] [--platform all|coupang|baemin]
disable-model-invocation: true
allowed-tools: Bash, Read, Edit, Write, Glob, Grep, CronCreate, CronDelete, Skill, Agent
---

# /collect-reviews — 배달앱 리뷰 수집

키워드를 주면 폰 연결 확인 → 화면 상태 점검 → 수집 실행 → /loop 모니터링 → 실패 시 /ralph-loop 자동 복구까지 전체 흐름을 자동화한다.

## 인자 파싱

`$ARGUMENTS`에서 파싱:

| 인자 | 필수 | 기본값 | 설명 |
|------|------|--------|------|
| `<keyword>` | O | - | 검색 키워드 (첫 번째 인자) |
| `--top N` | X | 10 | 상위 N개 매장 |
| `--max-reviews N` | X | 0 (전체) | 매장당 최대 리뷰 수 |
| `--platform` | X | all | coupang / baemin / all |

인자가 없으면 사용법을 출력하고 중단.

## 실행 순서

### Phase 1: Preflight — 필수 파일 + 기기 + 화면 점검

#### 1-1. 필수 파일 확인

아래 파일이 모두 존재하는지 확인:
- `scrape_keyword.py`
- `check_status.py`
- `platforms/base.py`
- `platforms/coupang_eats.py`
- `platforms/baemin.py`

하나라도 없으면 누락 목록을 출력하고 중단.

#### 1-2. ADB 기기 연결 확인

```bash
C:/platform-tools/adb.exe devices
```

- 기기가 0대면: "연결된 기기가 없습니다. USB + 디버깅을 확인하세요." → 중단
- `--platform all`이면 2대 이상 필요, 1대면 경고 후 계속

#### 1-3. 각 기기 포그라운드 앱 확인

```bash
adb -s <serial> shell "dumpsys window displays | grep mCurrentFocus"
```

- 쿠팡이츠(`com.coupang.mobile.eats`) 또는 배민(`com.sampleapp`)이 포그라운드인지 확인
- 아니면: "기기 <serial>에서 <앱이름>이 실행되지 않았습니다." → 중단

#### 1-4. 검색 결과 화면 확인

각 기기의 UI를 덤프하여 검색 결과 페이지인지 확인:

```python
# 배민
from platforms.baemin import detect_page, parse_search_results
root = dump_ui(serial)
page = detect_page(root)  # "search" 여야 함
stores = parse_search_results(root)  # 매장이 1개 이상 보여야 함

# 쿠팡이츠
from platforms.coupang_eats import detect_page, parse_search_results
```

- 검색 결과가 아니면: "기기 <serial>이 검색 결과 화면이 아닙니다. 앱에서 '<keyword>' 검색 후 다시 실행하세요." → 중단
- 매장이 감지되면: "기기 <serial>: <N>개 매장 보임 (첫 매장: <name>)" → 통과

#### 1-5. Preflight 결과 출력

```
=== Preflight 결과 ===
  필수 파일: 5/5 확인
  기기:
    526b0e9e  → 배민 검색 결과 (5개 매장 보임)
    RFKYC08C5SJ → 쿠팡이츠 검색 결과 (4개 매장 보임)
  준비 완료! 수집을 시작합니다.
```

### Phase 2: Execute — 수집 실행

```bash
python -u scrape_keyword.py --keyword <keyword> --top <N> --max-reviews <M> --platform <platform> > data/output.log 2>&1 &
```

- `-u` 플래그 필수 (stdout 버퍼링 해제)
- `Bash(run_in_background)` 사용

### Phase 3: Monitor — /loop + /ralph-loop 설정

#### 3-1. /loop 설정 (10분 간격)

CronCreate로 상태 확인 스케줄 등록:
```
cron: */10 * * * *
prompt: python check_status.py
```

#### 3-2. /ralph-loop 설정

아래 프롬프트로 ralph-loop을 시작한다. [ralph-prompt.md](ralph-prompt.md) 파일의 내용을 사용한다.

옵션:
- `--completion-promise "COLLECTION COMPLETE"`
- `--max-iterations 5`

### Phase 4: 즉시 상태 확인

설정 후 `data/status.json`을 읽어 현재 상태를 보여준다.

```
=== 수집 시작 ===
  키워드: 핫도그
  매장 수: 상위 10개
  매장당 리뷰: 전체
  모니터링: 10분 간격 (job: abc123)
  자동 복구: ralph-loop 활성 (max 5회)

현재 상태:
  status: running
  쿠팡이츠: 0/10 매장
  배민: 0/10 매장
```

## 사용 예시

```bash
# 기본: 핫도그 상위 10매장 전체 리뷰
/collect-reviews 핫도그

# 매장 5개, 매장당 최대 500건
/collect-reviews 치킨 --top 5 --max-reviews 500

# 배민만
/collect-reviews 피자 --platform baemin --top 3
```

## 중단 방법

1. 프로세스: `taskkill //PID $(cat data/pid) //F`
2. loop: CronDelete로 job 삭제
3. ralph-loop: `/cancel-ralph`
