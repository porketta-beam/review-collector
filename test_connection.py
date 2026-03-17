"""Appium + 쿠팡이츠 연결 테스트"""
from appium import webdriver
from appium.options.android import UiAutomator2Options
import time

options = UiAutomator2Options()
options.platform_name = "Android"
options.device_name = "R3CXB0LCP5Y"
options.app_package = "com.coupang.mobile.eats"
options.app_activity = ".presentation.splash.SplashActivity"
options.no_reset = True  # 앱 데이터 유지
options.auto_grant_permissions = True
options.new_command_timeout = 300

print("Appium에 연결 중...")
try:
    driver = webdriver.Remote("http://127.0.0.1:4723", options=options)
    print("연결 성공!")
    print(f"세션 ID: {driver.session_id}")

    # 5초 대기 후 현재 화면 정보 출력
    time.sleep(5)
    page = driver.page_source
    print(f"화면 XML 크기: {len(page)} bytes")
    print("앱이 정상적으로 실행되었습니다!")

    input("테스트 완료. Enter를 누르면 종료합니다...")
    driver.quit()
except Exception as e:
    print(f"오류 발생: {e}")
