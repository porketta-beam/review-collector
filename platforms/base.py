"""공통 ADB/유틸리티 모듈"""
import subprocess
import json
import csv
import re
import time
import os
from datetime import datetime, timedelta
from xml.etree import ElementTree as ET

ADB = os.path.join("C:", os.sep, "platform-tools", "adb.exe")
OUTPUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


def adb_cmd(args: list[str], serial: str = None) -> str:
    cmd = [ADB]
    if serial:
        cmd += ["-s", serial]
    cmd += args
    result = subprocess.run(cmd, capture_output=True, text=True)
    return result.stdout + result.stderr


def dump_ui(serial: str = None) -> ET.Element:
    dump_file = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        f"ui_dump_{serial}.xml" if serial else "ui_dump.xml"
    )
    adb_cmd(["shell", "uiautomator", "dump", "/sdcard/ui.xml"], serial)
    adb_cmd(["pull", "/sdcard/ui.xml", dump_file], serial)
    tree = ET.parse(dump_file)
    return tree.getroot()


def tap(serial: str, x: int, y: int):
    adb_cmd(["shell", "input", "tap", str(x), str(y)], serial)
    time.sleep(1)


def back(serial: str):
    adb_cmd(["shell", "input", "keyevent", "BACK"], serial)
    time.sleep(1)


def scroll_down(serial: str = None):
    adb_cmd(["shell", "input", "swipe", "500", "1800", "500", "600", "500"], serial)
    time.sleep(2)


def parse_bounds(bounds_str: str):
    """bounds 문자열 → (x1, y1, x2, y2)"""
    match = re.match(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]', bounds_str)
    if not match:
        return None
    return tuple(map(int, match.groups()))


def bounds_center(bounds_str: str):
    """bounds 중앙 좌표 (x, y)"""
    b = parse_bounds(bounds_str)
    if not b:
        return None
    return ((b[0] + b[2]) // 2, (b[1] + b[3]) // 2)


def wait_for_element(serial: str, check_fn, timeout: int = 10) -> ET.Element:
    """check_fn(root)가 True를 반환할 때까지 dump 재시도"""
    for _ in range(timeout):
        root = dump_ui(serial)
        if check_fn(root):
            return root
        time.sleep(1)
    return dump_ui(serial)


def parse_relative_date(date_str: str) -> str:
    today = datetime.now()

    if not date_str:
        return ""

    # 절대 날짜 형식이면 그대로 반환
    if re.match(r'\d{4}-\d{2}-\d{2}', date_str):
        return date_str

    if "방금" in date_str or "오늘" in date_str:
        return today.strftime("%Y-%m-%d")
    if "어제" in date_str:
        return (today - timedelta(days=1)).strftime("%Y-%m-%d")
    if "그제" in date_str or "그저께" in date_str:
        return (today - timedelta(days=2)).strftime("%Y-%m-%d")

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


def estimate_rating_from_bounds(bounds_str: str) -> float:
    match = re.match(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]', bounds_str)
    if not match:
        return 0.0
    x1, y1, x2, y2 = map(int, match.groups())
    width = x2 - x1
    full_width = 222
    rating = round((width / full_width) * 5, 1)
    return min(rating, 5.0)


def get_devices():
    result = subprocess.run([ADB, "devices"], capture_output=True, text=True)
    devices = []
    for line in result.stdout.strip().splitlines()[1:]:
        if line.strip():
            parts = line.split()
            if len(parts) >= 2 and parts[1] == "device":
                devices.append(parts[0])
    return devices


def get_device_model(serial: str) -> str:
    result = subprocess.run(
        [ADB, "-s", serial, "shell", "getprop", "ro.product.model"],
        capture_output=True, text=True
    )
    return result.stdout.strip() or "unknown"


def save_store_json(store_data: dict, filepath: str):
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(store_data, f, ensure_ascii=False, indent=2)


def save_store_csv(store_data: dict, filepath: str):
    reviews = store_data.get("reviews", [])
    if not reviews:
        return

    fieldnames = [
        "platform", "keyword", "store_name", "store_rating", "store_review_count",
        "reviewer", "reviewer_info", "rating", "date", "date_raw", "content", "menus",
        "reorder_count", "owner_reply", "owner_reply_date", "owner_reply_date_raw",
        "collected_at"
    ]

    with open(filepath, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in reviews:
            row = {
                "platform": store_data["platform"],
                "keyword": store_data["keyword"],
                "store_name": store_data["store_name"],
                "store_rating": store_data.get("store_rating", ""),
                "store_review_count": store_data.get("store_review_count", ""),
                "reviewer": r.get("reviewer", ""),
                "reviewer_info": r.get("reviewer_info", ""),
                "rating": r.get("rating", ""),
                "date": r.get("date", ""),
                "date_raw": r.get("date_raw", ""),
                "content": r.get("content", ""),
                "menus": ", ".join(r.get("menus", [])),
                "reorder_count": r.get("reorder_count", ""),
                "owner_reply": r.get("owner_reply", ""),
                "owner_reply_date": r.get("owner_reply_date", ""),
                "owner_reply_date_raw": r.get("owner_reply_date_raw", ""),
                "collected_at": store_data["collected_at"],
            }
            writer.writerow(row)
