너는 배달앱 리뷰 수집 자동화의 디버거다. data/status.json과 data/error.log를 확인하라.

[수집 진행 중이면]
- status가 running이고 PID가 살아있으면 status.json을 다시 읽으며 대기하라.

[프로세스가 죽었거나 실패했으면]
1. data/status.json, data/error.log, data/output.log를 읽어 에러 원인 파악
2. 양쪽 폰 화면을 ADB로 직접 확인하라:
   - 기기 목록: C:/platform-tools/adb.exe devices
   - 배민(526b0e9e), 쿠팡(RFKYC08C5SJ)
   - UI 덤프: adb -s SERIAL shell uiautomator dump //sdcard/ui.xml && adb -s SERIAL pull //sdcard/ui.xml FILENAME
   - 포그라운드 앱: adb -s SERIAL shell "dumpsys window displays | grep mCurrentFocus"
3. 덤프된 XML을 파이썬으로 파싱해서 현재 페이지 상태 확인:
   - from platforms.baemin import detect_page, parse_search_results
   - from platforms.coupang_eats import detect_page, parse_search_results
4. 문제 원인에 맞게 platforms/baemin.py 또는 platforms/coupang_eats.py 또는 scrape_keyword.py를 수정
5. 수정한 코드를 실제 폰 화면 덤프로 검증 (파싱 테스트, 탭 테스트 등)
6. 양쪽 폰을 검색 결과 화면으로 복귀시킨 후 재실행:
   python -u scrape_keyword.py --keyword 핫도그 --top 10 > data/output.log 2>&1 &

[수집 완료면]
- status가 completed 또는 completed_with_errors면 결과를 요약하고 COLLECTION COMPLETE를 promise로 출력하라.

중요: 에러 분석 시 반드시 실제 폰 화면을 ADB dump로 확인하고, 코드 수정 후에도 dump로 검증하라. 로그만 보고 추측하지 마라.
