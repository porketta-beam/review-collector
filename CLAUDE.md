# 배달 플랫폼 리뷰 수집 프로젝트

## 프로젝트 목적
자기 매장의 쿠팡이츠/배달의민족 리뷰를 자동 수집하여 CSV + JSON으로 저장.

## 현재 상태 (2026-03-17)
- **쿠팡이츠 첫 수집 완료: 명랑핫도그 한양대점 1,445건**
- 배달의민족 앱은 폰에 미설치 상태 → 설치 후 동일 방식 적용 예정

## 아키텍처 결정 과정

### 시도한 방법들
1. **방법 A: mitmproxy (네트워크 캡처)** → SSL Pinning으로 실패
   - 실제 폰 + mitmproxy 테스트 완료
   - 쿠팡이츠/배민 모두 "네트워크 연결이 원활하지 않습니다" → SSL Pinning 적용 확인
   - Frida 우회는 보안 솔루션(앱실링/LIAPP) 가능성으로 포기

2. **방법 B: Appium UI 자동화** → 에뮬레이터 대신 실제 폰 사용으로 변경
   - 에뮬레이터 감지 위험 없음, 앱 재설치 불필요
   - **최종 선택: ADB uiautomator dump + 스크롤 자동화**
   - Appium 서버 없이 ADB 직접 사용으로 단순화됨

### 최종 방식
```
ADB uiautomator dump → XML 파싱 → 스크롤 → 반복 → CSV/JSON 저장
```
- Appium 서버는 초기 테스트에만 사용, 실제 수집은 ADB 직접 호출
- `scrape_reviews.py`가 메인 수집 스크립트

## 환경 구성

### 설치된 도구
| 도구 | 경로/버전 |
|------|----------|
| Python | 3.13 (`py -3.13`으로 실행, 환경변수 미설정) |
| Java JDK | 17.0.18 (`C:\Program Files\Microsoft\jdk-17.0.18.8-hotspot`) |
| ADB | `C:\platform-tools\adb.exe` |
| Appium | 3.2.2 (npm global, UiAutomator2 드라이버 설치됨) |
| scrcpy | `C:\Users\JS\scrcpy-win64-v3.3.4\scrcpy.exe` (폰 미러링) |
| mitmproxy | Python 3.13 Scripts 폴더 (SSL 테스트용, 현재 불필요) |

### 폰 정보
- 기기: 갤럭시 S24+ (SM-S926N)
- Android: 16 (API 36)
- ADB 시리얼: R3CXB0LCP5Y
- USB 디버깅: 활성화 (보안 위험 자동 차단 OFF 필요)

### 앱 패키지명
- 쿠팡이츠: `com.coupang.mobile.eats`
- 배달의민족: 미설치 (패키지명 미확인)

## 파일 구조
```
review-collector/
├── CLAUDE.md              # 이 파일
├── scrape_reviews.py      # 메인 수집 스크립트 (ADB dump 방식)
├── test_connection.py     # Appium 연결 테스트 (초기 검증용)
├── test_adb.py            # ADB 경로/연결 테스트
├── ui_dump.xml            # UI 구조 덤프 (분석용)
├── ui_test.xml            # UI 테스트 덤프
└── data/                  # 수집 결과 저장 폴더
    ├── *.json
    └── *.csv
```

## scrape_reviews.py 핵심 로직

### 수집 흐름
1. `adb shell uiautomator dump` → 현재 화면 UI를 XML로 덤프
2. XML에서 리뷰 요소 파싱 (resource-id 기반)
3. 중복 체크 (리뷰어 + 내용 앞 30자)
4. `adb shell input swipe`로 스크롤
5. 5번 연속 새 리뷰 없으면 종료
6. CSV + JSON으로 저장

### 쿠팡이츠 리뷰 UI resource-id 맵
| 데이터 | resource-id |
|--------|------------|
| 작성자 | `com.coupang.mobile.eats:id/reviewWriter` |
| 작성자 정보 | `com.coupang.mobile.eats:id/writerReviewRating` |
| 별점 (이미지) | `com.coupang.mobile.eats:id/reviewRating` |
| 날짜 | `com.coupang.mobile.eats:id/reviewDate` |
| 리뷰 내용 | `com.coupang.mobile.eats:id/reviewContent` |
| 주문 메뉴 | `com.coupang.mobile.eats:id/buttonTextView` |
| 매장명 | `com.coupang.mobile.eats:id/storeTitleTextView` |
| RecyclerView | `com.coupang.mobile.eats:id/recyclerView` |

### 별점 추정
- `reviewRating`은 이미지(android.view.View)로 text/content-desc 없음
- bounds 너비로 추정: 별 5개 = 약 222px (bounds [63,496][285,538])
- `writerReviewRating`에 "평균별점 X.X" 정보 있으나, 이건 작성자의 전체 평균이지 해당 리뷰의 별점이 아님
- **개별 리뷰 별점 정확한 추출은 미해결 과제**

### 알려진 이슈
- 별점: 이미지 기반이라 정확한 값 추출 어려움 (bounds 추정은 부정확할 수 있음)
- 상대 날짜: "5일 전", "1주 전" 등을 절대 날짜로 변환 (근사치)
- 메뉴 항목: 여러 메뉴가 있을 때 다른 리뷰의 메뉴와 섞일 가능성
- 사장님 답글: 아직 파싱하지 않음
- 리뷰에 사진이 있는 경우 content가 dump에 안 보일 수 있음 (사진이 화면을 차지)

## 첫 수집 결과 (명랑핫도그 한양대점, 2026-03-17)

### 수집 통계
| 항목 | 수치 |
|------|------|
| 총 리뷰 | 1,445건 |
| 리뷰 내용 | 1,445/1,445 (100%) |
| 날짜 | 1,445/1,445 (100%) |
| 별점 | 1,445/1,445 (100%) |
| 메뉴 | 190/1,445 (13%) |
| 기간 | 2023-03-18 ~ 2026-03-10 (약 3년치) |

### 출력 파일
- `data/명랑핫도그_한양대점_20260317_1711.json`
- `data/명랑핫도그_한양대점_20260317_1711.csv` (utf-8-sig, Excel 호환)

### JSON 데이터 구조 (실제 수집 결과)
```json
{
  "reviewer": "이**",
  "reviewer_info": "리뷰 295 ∙ 평균별점 4.9",
  "rating": 5.0,
  "date_raw": "1주 전",
  "date": "2026-03-10",
  "content": "떡볶이 치즈 너무 굳어서 왔는데 치즈맛이 다른 지점이랑 다른 것 같아 아쉬웠어요ㅜ",
  "menus": [
    "통가래떡 핫도그",
    "의성 마늘0 크런치 핫도그",
    "감자 핫도그",
    "럭키 치즈떡볶이"
  ],
  "store_name": "명랑핫도그 한양대점",
  "collected_at": "2026-03-17 15:42"
}
```

### 필드 설명
| 필드 | 타입 | 설명 | 비고 |
|------|------|------|------|
| `reviewer` | string | 작성자 (마스킹됨) | "이**", "김**" 등 |
| `reviewer_info` | string | 작성자 리뷰수/평균별점 | "리뷰 295 ∙ 평균별점 4.9" |
| `rating` | float | 별점 (1.0~5.0) | bounds 너비 기반 추정값, 정확도 미검증 |
| `date_raw` | string | 원본 상대 날짜 | "5일 전", "1주 전", "3년 전" 등 |
| `date` | string | 변환된 절대 날짜 | YYYY-MM-DD (근사치) |
| `content` | string | 리뷰 본문 | 100% 수집됨 |
| `menus` | list[str] | 주문 메뉴 목록 | 13%만 수집됨 (사진 리뷰에서 누락) |
| `store_name` | string | 매장명 | |
| `collected_at` | string | 수집 시각 | YYYY-MM-DD HH:MM |

### CSV 컬럼 순서
`store_name, reviewer, reviewer_info, rating, date, date_raw, content, menus, collected_at`
- menus는 쉼표로 join된 문자열 (예: "통가래떡 핫도그, 감자 핫도그")

### 데이터 품질 이슈
- **메뉴 13% 수집률**: 사진이 화면을 차지하는 리뷰에서 메뉴 태그가 dump에 안 잡힘
- **별점 정확도 미검증**: bounds 너비 추정 방식이라 실제 값과 차이 있을 수 있음 (대부분 5.0으로 나옴)
- **날짜 근사치**: "3년 전" → 365*3일 전으로 계산하므로 ±수일 오차

## TODO
- [x] 첫 수집 결과 확인 후 데이터 품질 검증
- [ ] 별점 추출 방식 개선 (현재 대부분 5.0으로 추정되는 문제)
- [ ] 메뉴 수집률 개선 (사진 리뷰 스크롤 처리)
- [ ] 사장님 답글 수집 추가
- [ ] 배달의민족 앱 설치 후 동일 방식 적용 (resource-id 분석 필요)
- [ ] 수집 속도/안정성 개선 (스크롤 간격, 대기 시간 조정)

## 사용법
```bash
# 1. 폰 USB 연결 + USB 디버깅 활성화
# 2. 쿠팡이츠 앱에서 매장 → 리뷰 탭까지 이동
# 3. 스크립트 실행
cd C:\Users\JS\DEV\review-collector
py -3.13 scrape_reviews.py
# 자동으로 스크롤하며 수집 → data/ 폴더에 CSV+JSON 저장
```

## 주의사항
- Python 실행: `py -3.13` (환경변수 미설정)
- ADB 경로: `os.path.join("C:", os.sep, "platform-tools", "adb.exe")` 형태 사용
  - bash에서는 `/c/platform-tools/adb.exe`
  - Python subprocess에서는 `C:\platform-tools\adb.exe` 또는 os.path.join 사용
- Windows Git Bash 환경에서 `/sdcard/` 경로가 Git 설치 경로로 변환되는 문제 있음
  - `adb pull` 시 `//sdcard/ui.xml` 또는 Python subprocess에서 직접 실행
- Appium 서버 시작 시 JAVA_HOME, ANDROID_HOME 환경변수 필요
