"""쿠팡이츠 리뷰 수집 스크립트 - 다중 기기 지원
사전 조건:
1. 폰에서 쿠팡이츠 앱 → 매장 → 리뷰 탭까지 이동한 상태
2. USB 디버깅 연결됨
"""
import subprocess
import json
import csv
import re
import time
import os
import threading
from datetime import datetime, timedelta
from xml.etree import ElementTree as ET

ADB = os.path.join("C:", os.sep, "platform-tools", "adb.exe")
OUTPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def get_devices():
    """연결된 기기 목록 반환 [(시리얼, 상태), ...]"""
    result = subprocess.run([ADB, "devices"], capture_output=True, text=True)
    devices = []
    for line in result.stdout.strip().splitlines()[1:]:
        if line.strip():
            parts = line.split()
            devices.append((parts[0], parts[1] if len(parts) > 1 else "unknown"))
    return devices


def get_device_model(serial):
    """기기 모델명 조회"""
    result = subprocess.run(
        [ADB, "-s", serial, "shell", "getprop", "ro.product.model"],
        capture_output=True, text=True
    )
    return result.stdout.strip() or "알 수 없음"


def adb_cmd(args: list[str], serial: str = None) -> str:
    cmd = [ADB]
    if serial:
        cmd += ["-s", serial]
    cmd += args
    result = subprocess.run(cmd, capture_output=True, text=True)
    return result.stdout + result.stderr


def dump_ui(serial: str = None) -> ET.Element:
    """현재 화면의 UI XML을 덤프하고 파싱"""
    dump_file = f"ui_dump_{serial}.xml" if serial else "ui_dump.xml"
    adb_cmd(["shell", "uiautomator", "dump", "/sdcard/ui.xml"], serial)
    adb_cmd(["pull", "/sdcard/ui.xml", dump_file], serial)
    tree = ET.parse(dump_file)
    return tree.getroot()


def scroll_down(serial: str = None):
    """화면을 아래로 스크롤"""
    adb_cmd(["shell", "input", "swipe", "500", "1800", "500", "600", "500"], serial)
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


def collect_reviews(serial: str = None, label: str = ""):
    """한 기기에서 리뷰 수집 실행"""
    tag = f"[{label}] " if label else ""

    print(f"{tag}매장명 확인 중...")
    root = dump_ui(serial)
    store_name = get_store_name(root)
    print(f"{tag}매장명: {store_name}")

    all_reviews = []
    seen_keys = set()
    no_new_count = 0
    max_no_new = 5
    collected_at = datetime.now().strftime("%Y-%m-%d %H:%M")

    print(f"{tag}수집 시작... (새 리뷰가 {max_no_new}번 연속 없으면 자동 종료)")
    print("-" * 50)

    while True:
        root = dump_ui(serial)
        new_reviews = extract_reviews_from_xml(root)

        added = 0
        for review in new_reviews:
            key = f"{review.get('reviewer', '')}_{review.get('content', '')[:30]}"
            if key not in seen_keys:
                seen_keys.add(key)
                review["store_name"] = store_name
                review["collected_at"] = collected_at
                all_reviews.append(review)
                added += 1

        if added > 0:
            no_new_count = 0
            print(f"{tag}  +{added} 리뷰 수집 (총 {len(all_reviews)}건)")
        else:
            no_new_count += 1
            print(f"{tag}  새 리뷰 없음 ({no_new_count}/{max_no_new})")

        if no_new_count >= max_no_new:
            print(f"{tag}{max_no_new}번 연속 새 리뷰 없음 → 수집 종료")
            break

        scroll_down(serial)

    print(f"{tag}총 {len(all_reviews)}건 수집 완료")

    if all_reviews:
        safe_name = re.sub(r'[^\w가-힣]', '_', store_name)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M")

        json_path = f"{OUTPUT_DIR}/{safe_name}_{timestamp}.json"
        csv_path = f"{OUTPUT_DIR}/{safe_name}_{timestamp}.csv"

        save_to_json(all_reviews, json_path)
        save_to_csv(all_reviews, csv_path)
    else:
        print(f"{tag}수집된 리뷰가 없습니다.")


def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    print("=" * 50)
    print("쿠팡이츠 리뷰 수집기")
    print("=" * 50)
    print("폰에서 쿠팡이츠 리뷰 탭이 열려있어야 합니다.")
    print()

    devices = get_devices()

    if not devices:
        print("연결된 기기가 없습니다.")
        print("USB 연결 + USB 디버깅 활성화를 확인하세요.")
        return

    print(f"연결된 기기: {len(devices)}대\n")
    for i, (serial, status) in enumerate(devices):
        model = get_device_model(serial)
        print(f"  [{i + 1}] {serial}  ({model})  - {status}")
    print()

    # 1대면 바로 실행
    if len(devices) == 1:
        serial, _ = devices[0]
        collect_reviews(serial)
        return

    # 2대 이상이면 선택
    print("실행할 기기를 선택하세요:")
    print(f"  번호 입력 (예: 1)    → 해당 기기만 수집")
    print(f"  a 입력               → 전체 동시 수집")
    choice = input("\n선택: ").strip().lower()

    if choice == "a":
        threads = []
        for serial, _ in devices:
            model = get_device_model(serial)
            t = threading.Thread(
                target=collect_reviews,
                args=(serial, model),
            )
            threads.append(t)
            t.start()
        for t in threads:
            t.join()
        print("\n" + "=" * 50)
        print("전체 수집 완료")
    else:
        try:
            idx = int(choice) - 1
            if 0 <= idx < len(devices):
                serial, _ = devices[idx]
                collect_reviews(serial)
            else:
                print("잘못된 번호입니다.")
        except ValueError:
            print("잘못된 입력입니다.")


if __name__ == "__main__":
    main()
