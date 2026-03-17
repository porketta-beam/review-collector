"""쿠팡이츠 리뷰 수집 스크립트
사전 조건:
1. 폰에서 쿠팡이츠 앱 → 매장 → 리뷰 탭까지 이동한 상태
2. Appium 서버 실행 중 (appium --port 4723)
3. USB 디버깅 연결됨
"""
import subprocess
import json
import csv
import re
import time
from datetime import datetime, timedelta
from xml.etree import ElementTree as ET

import os
ADB = os.path.join("C:", os.sep, "platform-tools", "adb.exe")
OUTPUT_DIR = os.path.join("C:", os.sep, "Users", "JS", "DEV", "review-collector", "data")


def adb_cmd(args: list[str]) -> str:
    result = subprocess.run([ADB] + args, capture_output=True, text=True)
    return result.stdout + result.stderr


def dump_ui() -> ET.Element:
    """현재 화면의 UI XML을 덤프하고 파싱"""
    adb_cmd(["shell", "uiautomator", "dump", "/sdcard/ui.xml"])
    adb_cmd(["pull", "/sdcard/ui.xml", "ui_dump.xml"])
    tree = ET.parse("ui_dump.xml")
    return tree.getroot()


def scroll_down():
    """화면을 아래로 스크롤"""
    adb_cmd(["shell", "input", "swipe", "500", "1800", "500", "600", "500"])
    time.sleep(2)


def get_store_name(root: ET.Element) -> str:
    """매장명 추출"""
    for node in root.iter("node"):
        if node.get("resource-id") == "com.coupang.mobile.eats:id/storeTitleTextView":
            return node.get("text", "")
    return "unknown"


def estimate_rating_from_bounds(bounds_str: str) -> float:
    """별점 이미지의 너비로 별점 추정 (5개 별 = 전체 너비)"""
    match = re.match(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]', bounds_str)
    if not match:
        return 0.0
    x1, y1, x2, y2 = map(int, match.groups())
    width = x2 - x1
    # 별 5개 = 약 222px (63~285), 별 1개 = 약 44.4px
    full_width = 222
    rating = round((width / full_width) * 5, 1)
    return min(rating, 5.0)


def parse_relative_date(date_str: str) -> str:
    """상대 날짜를 절대 날짜로 변환"""
    today = datetime.now()

    if "방금" in date_str:
        return today.strftime("%Y-%m-%d")

    match = re.search(r'(\d+)', date_str)
    if not match:
        return date_str

    num = int(match.group(1))

    if "분" in date_str:
        result = today - timedelta(minutes=num)
    elif "시간" in date_str:
        result = today - timedelta(hours=num)
    elif "일" in date_str:
        result = today - timedelta(days=num)
    elif "주" in date_str:
        result = today - timedelta(weeks=num)
    elif "달" in date_str or "개월" in date_str:
        result = today - timedelta(days=num * 30)
    elif "년" in date_str:
        result = today - timedelta(days=num * 365)
    else:
        return date_str

    return result.strftime("%Y-%m-%d")


def extract_reviews_from_xml(root: ET.Element) -> list[dict]:
    """XML에서 리뷰 데이터 추출"""
    reviews = []

    # LinearLayout들 중 reviewHeader를 포함하는 것이 리뷰 컨테이너
    for node in root.iter("node"):
        if node.get("class") != "android.widget.LinearLayout":
            continue

        # 이 컨테이너 안에 reviewHeader가 있는지 확인
        review_data = {}
        has_review = False

        for child in node.iter("node"):
            rid = child.get("resource-id", "")

            if rid == "com.coupang.mobile.eats:id/reviewWriter":
                review_data["reviewer"] = child.get("text", "")
                has_review = True

            elif rid == "com.coupang.mobile.eats:id/writerReviewRating":
                review_data["reviewer_info"] = child.get("text", "")

            elif rid == "com.coupang.mobile.eats:id/reviewRating":
                bounds = child.get("bounds", "")
                review_data["rating"] = estimate_rating_from_bounds(bounds)

            elif rid == "com.coupang.mobile.eats:id/reviewDate":
                raw_date = child.get("text", "")
                review_data["date_raw"] = raw_date
                review_data["date"] = parse_relative_date(raw_date)

            elif rid == "com.coupang.mobile.eats:id/reviewContent":
                review_data["content"] = child.get("text", "")

            elif rid == "com.coupang.mobile.eats:id/buttonTextView":
                if "menus" not in review_data:
                    review_data["menus"] = []
                review_data["menus"].append(child.get("text", ""))

        if has_review and "content" in review_data:
            reviews.append(review_data)

    return reviews


def save_to_json(reviews: list[dict], filepath: str):
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(reviews, f, ensure_ascii=False, indent=2)
    print(f"JSON 저장 완료: {filepath} ({len(reviews)}건)")


def save_to_csv(reviews: list[dict], filepath: str):
    if not reviews:
        return

    fieldnames = ["store_name", "reviewer", "reviewer_info", "rating",
                  "date", "date_raw", "content", "menus", "collected_at"]

    with open(filepath, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in reviews:
            row = {**r}
            row["menus"] = ", ".join(r.get("menus", []))
            writer.writerow(row)

    print(f"CSV 저장 완료: {filepath} ({len(reviews)}건)")


def main():
    import os
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    print("=" * 50)
    print("쿠팡이츠 리뷰 수집기")
    print("=" * 50)
    print("폰에서 쿠팡이츠 리뷰 탭이 열려있어야 합니다.")
    print()

    # 매장명 확인
    root = dump_ui()
    store_name = get_store_name(root)
    print(f"매장명: {store_name}")

    all_reviews = []
    seen_keys = set()
    no_new_count = 0
    max_no_new = 5  # 5번 연속 새 리뷰 없으면 종료
    collected_at = datetime.now().strftime("%Y-%m-%d %H:%M")

    print(f"\n수집 시작... (새 리뷰가 {max_no_new}번 연속 없으면 자동 종료)")
    print("-" * 50)

    while True:
        root = dump_ui()
        new_reviews = extract_reviews_from_xml(root)

        added = 0
        for review in new_reviews:
            # 중복 체크: 리뷰 내용 + 작성자로 고유키 생성
            key = f"{review.get('reviewer', '')}_{review.get('content', '')[:30]}"
            if key not in seen_keys:
                seen_keys.add(key)
                review["store_name"] = store_name
                review["collected_at"] = collected_at
                all_reviews.append(review)
                added += 1

        if added > 0:
            no_new_count = 0
            print(f"  +{added} 리뷰 수집 (총 {len(all_reviews)}건)")
        else:
            no_new_count += 1
            print(f"  새 리뷰 없음 ({no_new_count}/{max_no_new})")

        if no_new_count >= max_no_new:
            print(f"\n{max_no_new}번 연속 새 리뷰 없음 → 수집 종료")
            break

        # 스크롤
        scroll_down()

    print("=" * 50)
    print(f"총 {len(all_reviews)}건 수집 완료")

    if all_reviews:
        safe_name = re.sub(r'[^\w가-힣]', '_', store_name)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M")

        json_path = f"{OUTPUT_DIR}/{safe_name}_{timestamp}.json"
        csv_path = f"{OUTPUT_DIR}/{safe_name}_{timestamp}.csv"

        save_to_json(all_reviews, json_path)
        save_to_csv(all_reviews, csv_path)
    else:
        print("수집된 리뷰가 없습니다.")


if __name__ == "__main__":
    main()
