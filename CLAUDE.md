# 배달 플랫폼 리뷰 수집 프로젝트

## 프로젝트 목적
키워드 검색 기반으로 쿠팡이츠/배달의민족 상위 매장 리뷰를 자동 수집하여 CSV + JSON으로 저장.

## 현재 상태 (2026-03-19)
- **키워드 "핫도그" 본 수집 완료**
  - 쿠팡이츠: 6매장 5,352건
  - 배달의민족: 8매장 528건
  - 합계: 14매장 5,880건 (에러 0건, 약 7시간 소요)
- 두 플랫폼 동시 수집 지원 (각 폰에서 병렬 실행)

## 아키텍처

### 최종 방식
```
ADB uiautomator dump → XML 파싱 → 스크롤 → 반복 → CSV/JSON 저장
```
- 2대 폰(쿠팡이츠 + 배민)을 USB로 연결, 각각 스레드로 동시 수집
- `scrape_keyword.py`가 메인 수집 스크립트 (키워드 기반 다중 매장)
- `scrape_reviews.py`는 단일 매장 수집용 (초기 버전)

### 수집 흐름 (단일 패스 방식)
1. 검색 결과 화면에서 위→아래로 스크롤하며 매장 발견
2. 처리하지 않은 매장이면 즉시 진입 → 리뷰 탭 → 리뷰 수집
3. 수집 완료 후 BACK으로 검색 결과 복귀 (스크롤 위치 유지됨)
4. top_n개 처리할 때까지 반복

> **설계 핵심**: 스크롤 복귀(위로 올리기) 없이 한 방향으로만 진행.
> 배민 검색 결과에서 위로 스크롤하면 pull-to-refresh가 트리거되어 리스트가 리로드됨.

### 시도했던 방법들
1. **mitmproxy (네트워크 캡처)** → SSL Pinning으로 실패
2. **Appium UI 자동화** → ADB 직접 사용으로 단순화

## 환경 구성

### 설치된 도구
| 도구 | 경로/버전 |
|------|----------|
| Python | 3.13 (`python` 또는 `py -3.13`) |
| ADB | `C:\platform-tools\adb.exe` |
| scrcpy | 폰 미러링용 |

### 폰 정보
| 역할 | 기기 | 시리얼 |
|------|------|--------|
| 배달의민족 | 구형 폰 | 526b0e9e |
| 쿠팡이츠 | 갤럭시 S24+ | RFKYC08C5SJ |

### 앱 패키지명
- 쿠팡이츠: `com.coupang.mobile.eats`
- 배달의민족: `com.sampleapp`

## 파일 구조
```
review-collector/
├── CLAUDE.md                # 이 파일
├── scrape_keyword.py        # 메인: 키워드 기반 다중 매장 수집
├── scrape_reviews.py        # 단일 매장 수집 (초기 버전)
├── check_status.py          # 수집 상태 확인 (/loop 연동)
├── platforms/               # 플랫폼별 파싱/네비게이션 모듈
│   ├── __init__.py
│   ├── base.py              # 공통: ADB, dump_ui, scroll, 날짜변환 등
│   ├── coupang_eats.py      # 쿠팡이츠: 검색결과/리뷰 파싱, 네비게이션
│   └── baemin.py            # 배민: 검색결과/리뷰 파싱, 네비게이션
├── data/                    # 수집 결과 저장
│   ├── status.json          # 수집 진행 상태
│   ├── error.log            # 에러 로그
│   ├── *_combined.json      # 플랫폼별 통합 결과
│   ├── *.json               # 매장별 결과
│   └── *.csv                # 매장별 CSV (utf-8-sig)
└── ui_dump_*.xml            # UI 덤프 (디버깅용, git 제외)
```

## scrape_keyword.py 핵심 로직

### 상태 관리
- `data/status.json`: running/completed/completed_with_errors/failed 상태 추적
- `data/pid`: 프로세스 생존 확인용 PID 파일
- `data/error.log`: 매장별 에러 traceback
- 스레드 안전: `_status_lock`으로 동시 쓰기 보호

### 에러 핸들링
- 매장 단위 try/except: 한 매장 에러 시 다음 매장으로 계속
- 에러 후 검색 결과로 복귀 시도
- `check_status.py`로 외부에서 모니터링 가능

### CLI 옵션
```bash
python -u scrape_keyword.py --keyword 핫도그 --top 10
python -u scrape_keyword.py --keyword 핫도그 --top 10 --max-reviews 500
python -u scrape_keyword.py --keyword 핫도그 --platform coupang
```
- `--keyword`: 검색 키워드 (필수)
- `--top N`: 상위 N개 매장 (기본 10)
- `--max-reviews N`: 매장당 최대 리뷰 수 (0=전체, 기본 0)
- `--platform`: coupang/baemin/all (기본 all)
- `-u` 플래그: stdout 버퍼링 해제 (로그 파일 리다이렉트 시 필수)

## 플랫폼별 파싱

### 쿠팡이츠 (resource-id 기반)
| 데이터 | resource-id |
|--------|------------|
| 작성자 | `com.coupang.mobile.eats:id/reviewWriter` |
| 작성자 정보 | `com.coupang.mobile.eats:id/writerReviewRating` |
| 별점 (이미지) | `com.coupang.mobile.eats:id/reviewRating` |
| 날짜 | `com.coupang.mobile.eats:id/reviewDate` |
| 리뷰 내용 | `com.coupang.mobile.eats:id/reviewContent` |
| 주문 메뉴 | `com.coupang.mobile.eats:id/buttonTextView` |

### 배달의민족 (content-desc / 텍스트 기반)
- **검색 결과**: 전체 너비 clickable View가 매장 카드, 안에 매장명(`content-desc`에 "매장명, 준비중" 형태)/별점(`desc="별점 X.X"`)/리뷰수(`desc="XXX개"`)
- **리뷰**: `content-desc`에 "님이 작성한 리뷰 더보기"로 리뷰 시작 감지, Y좌표 순서로 필드 매칭
- **매장 탭**: 이미지 노드가 아닌 부모 clickable 카드 중앙을 탭해야 함
- **사장님 답글**: 파싱 지원 (owner_reply, owner_reply_date)

## 수집 결과 (2026-03-19, 키워드: "핫도그")

### 쿠팡이츠 (6매장, 5,352건)
| # | 매장 | 리뷰 |
|---|------|------|
| 1 | 백억커피 성수점 | 397건 |
| 2 | 플러스82 건대점 | 728건 |
| 3 | 국민우유집&카페-숍 건대직영점 | 2,633건 |
| 4 | 테이큰커피 | 119건 |
| 5 | 명랑핫도그 건대1호점 | 1,163건 |
| 6 | 백억커피 화양점 | 312건 |

### 배달의민족 (8매장, 528건)
| # | 매장 | 리뷰 |
|---|------|------|
| 1 | 서울휴게소 본점 | 202건 |
| 2 | 명랑핫도그 건대1호점 | 133건 |
| 3 | 백억커피 왕십리점 | 9건 |
| 4 | 도로시핫도그 왕십리점 | 53건 |
| 5 | 쌀똑모짜 | 35건 |
| 6 | 명랑핫도그 자양3동점 | 27건 |
| 7 | 명랑쌀핫도그 세종대점 | 65건 |
| 8 | FIRE핫도그 동대문 | 4건 |

### JSON 데이터 구조
```json
{
  "platform": "coupang_eats",
  "keyword": "핫도그",
  "store_name": "백억커피 성수점",
  "store_rating": "4.9",
  "store_review_count": "566",
  "collected_at": "2026-03-18 22:02",
  "reviews": [
    {
      "reviewer": "송**",
      "reviewer_info": "리뷰 113 ∙ 평균별점 5.0",
      "rating": 5.0,
      "date_raw": "3일 전",
      "date": "2026-03-15",
      "reorder_count": "3번째 재주문",
      "content": "잘마셨어요",
      "menus": ["[BEST][아메리카노 4캔 행사 중]"]
    }
  ]
}
```

### CSV 컬럼
`platform, keyword, store_name, store_rating, store_review_count, reviewer, reviewer_info, rating, date, date_raw, content, menus, reorder_count, owner_reply, owner_reply_date, owner_reply_date_raw, collected_at`

## 알려진 이슈 / 학습
- **배민 pull-to-refresh**: 위로 스크롤하면 리스트가 리로드됨 → 단일 패스 방식으로 해결
- **배민 매장 탭**: clickable 카드 중앙을 탭해야 함 (이미지 노드 탭 시 작동 안 함)
- **배민 검색 결과 파싱**: 카드(전체 너비 clickable View) 기반으로 파싱해야 함 (이미지 높이 기반 불가)
- **쿠팡이츠 별점**: 이미지 bounds 너비 추정 (정확도 미검증)
- **상대 날짜**: "3년 전" 등은 근사치 변환 (±수일 오차)
- **stdout 버퍼링**: `python -u` 플래그 필수 (로그 파일 리다이렉트 시)

## TODO
- [x] 쿠팡이츠 단일 매장 수집
- [x] 배달의민족 지원 추가
- [x] 키워드 기반 다중 매장 수집
- [x] 에러 핸들링 + 상태 파일
- [x] 본 수집 실행 (핫도그 10매장)
- [ ] 별점 추출 방식 개선
- [ ] 매장당 max-reviews 설정하여 대형 매장 시간 단축
- [ ] 수집 속도 개선 (스크롤 간격, 대기 시간 조정)

## 사용법
```bash
# 1. 양쪽 폰 USB 연결 + USB 디버깅 활성화
# 2. 각 폰에서 해당 앱 → 키워드 검색 결과 화면까지 이동
# 3. 수집 실행
python -u scrape_keyword.py --keyword 핫도그 --top 10 > data/output.log 2>&1 &

# 4. 상태 확인
python check_status.py

# 5. (선택) Claude Code /loop으로 자동 모니터링
# /loop 10m python check_status.py
```

## 주의사항
- ADB 경로: `C:\platform-tools\adb.exe`
  - bash에서는 `/c/platform-tools/adb.exe`
- Windows Git Bash에서 `/sdcard/` 경로가 Git 설치 경로로 변환됨
  - `//sdcard/ui.xml` 사용 또는 Python subprocess에서 직접 실행
- 대형 매장(리뷰 2,000건+)은 수 시간 소요 → `--max-reviews`로 제한 권장
