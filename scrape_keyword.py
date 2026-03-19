"""키워드 기반 다중 플랫폼 리뷰 수집 스크립트
사전 조건: 양쪽 폰에서 키워드 검색 결과 화면을 띄워놓은 상태
"""
import argparse
import json
import logging
import os
import re
import threading
import time
import traceback
from datetime import datetime

from platforms.base import (
    dump_ui, scroll_down, back, get_devices, get_device_model,
    save_store_json, save_store_csv, OUTPUT_DIR,
)
from platforms import coupang_eats, baemin

# 상태 파일 경로
STATUS_FILE = os.path.join(OUTPUT_DIR, "status.json")
PID_FILE = os.path.join(OUTPUT_DIR, "pid")
ERROR_LOG = os.path.join(OUTPUT_DIR, "error.log")

# 스레드 안전한 상태 관리
_status_lock = threading.Lock()

# 기기 시리얼 → 플랫폼 매핑 (자동 감지)
PLATFORM_MAP = {
    "coupang_eats": {
        "package": "com.coupang.mobile.eats",
        "module": coupang_eats,
        "label": "쿠팡이츠",
    },
    "baemin": {
        "package": "com.sampleapp",
        "module": baemin,
        "label": "배달의민족",
    },
}


def _setup_error_logger():
    """에러 로그 파일 설정"""
    logger = logging.getLogger("scrape_keyword")
    if not logger.handlers:
        handler = logging.FileHandler(ERROR_LOG, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.ERROR)
    return logger


def load_status() -> dict:
    """현재 상태 파일 읽기"""
    if os.path.exists(STATUS_FILE):
        with open(STATUS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_status(status: dict):
    """상태 파일 저장 (스레드 안전)"""
    with _status_lock:
        with open(STATUS_FILE, "w", encoding="utf-8") as f:
            json.dump(status, f, ensure_ascii=False, indent=2)


def update_platform_status(status: dict, platform_key: str, **kwargs):
    """플랫폼별 상태 업데이트 (스레드 안전)"""
    with _status_lock:
        if "results" not in status:
            status["results"] = {}
        if platform_key not in status["results"]:
            status["results"][platform_key] = {"stores_done": 0, "stores_total": 0, "reviews": 0}
        status["results"][platform_key].update(kwargs)
        with open(STATUS_FILE, "w", encoding="utf-8") as f:
            json.dump(status, f, ensure_ascii=False, indent=2)


def add_error(status: dict, store: str, platform: str, error: str):
    """에러 기록 추가 (스레드 안전)"""
    with _status_lock:
        if "errors" not in status:
            status["errors"] = []
        status["errors"].append({
            "store": store,
            "platform": platform,
            "error": error,
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        with open(STATUS_FILE, "w", encoding="utf-8") as f:
            json.dump(status, f, ensure_ascii=False, indent=2)


def detect_platform(serial: str) -> dict | None:
    """현재 포그라운드 앱으로 플랫폼 자동 감지"""
    from platforms.base import adb_cmd
    output = adb_cmd(["shell", "dumpsys", "window", "displays"], serial)
    for line in output.splitlines():
        if "mCurrentFocus" in line or "mFocusedApp" in line:
            for key, info in PLATFORM_MAP.items():
                if info["package"] in line:
                    return {**info, "platform_key": key}
    return None


def collect_store_list(serial: str, platform_mod, top_n: int, tag: str) -> tuple[list[dict], int]:
    """검색 결과에서 상위 N개 매장 수집. (매장 목록, 스크롤 횟수) 반환"""
    stores = []
    seen_names = set()
    no_new_count = 0
    scroll_count = 0

    print(f"{tag}검색 결과에서 상위 {top_n}개 매장 수집 중...")

    while len(stores) < top_n:
        root = dump_ui(serial)
        new_stores = platform_mod.parse_search_results(root)

        added = 0
        for s in new_stores:
            name = s.get("name", "")
            if name and name not in seen_names:
                seen_names.add(name)
                stores.append(s)
                added += 1
                print(f"{tag}  [{len(stores)}] {name} (별점 {s.get('rating', '?')}, 리뷰 {s.get('review_count', '?')}건)")
                if len(stores) >= top_n:
                    break

        if added == 0:
            no_new_count += 1
            if no_new_count >= 5:
                print(f"{tag}  더 이상 매장을 찾을 수 없음 (총 {len(stores)}개)")
                break
        else:
            no_new_count = 0

        if len(stores) < top_n:
            scroll_down(serial)
            scroll_count += 1

    return stores[:top_n], scroll_count


def collect_reviews_for_store(serial: str, platform_mod, max_reviews: int, tag: str) -> list[dict]:
    """현재 리뷰 페이지에서 리뷰 수집 (스크롤)"""
    all_reviews = []
    seen_keys = set()
    no_new_count = 0

    while True:
        root = dump_ui(serial)
        new_reviews = platform_mod.parse_reviews(root)

        added = 0
        for review in new_reviews:
            key = f"{review.get('reviewer', '')}_{review.get('content', '')[:30]}"
            if key not in seen_keys:
                seen_keys.add(key)
                all_reviews.append(review)
                added += 1
                if max_reviews and len(all_reviews) >= max_reviews:
                    break

        if max_reviews and len(all_reviews) >= max_reviews:
            print(f"{tag}    리뷰 {max_reviews}개 도달 → 수집 중단")
            break

        if added > 0:
            no_new_count = 0
            print(f"{tag}    +{added} 리뷰 (총 {len(all_reviews)}건)")
        else:
            no_new_count += 1
            if no_new_count >= 5:
                print(f"{tag}    수집 완료 (총 {len(all_reviews)}건)")
                break

        scroll_down(serial)

    return all_reviews


def collect_keyword(serial: str, keyword: str, top_n: int, max_reviews: int, status: dict):
    """한 기기에서 키워드 기반 전체 수집 실행 — 단일 패스 방식

    검색 결과를 위에서 아래로 스크롤하면서:
    1) 화면에 보이는 매장 감지
    2) 아직 처리하지 않은 매장이면 즉시 진입 → 리뷰 수집 → 복귀
    3) top_n개 처리하면 종료
    스크롤 복귀 없이 한 방향으로만 진행하므로 pull-to-refresh 문제 회피.
    """
    error_logger = _setup_error_logger()

    platform_info = detect_platform(serial)
    if not platform_info:
        print(f"[{serial}] 플랫폼을 감지할 수 없습니다.")
        return

    platform_mod = platform_info["module"]
    platform_key = platform_info["platform_key"]
    tag = f"[{platform_info['label']}] "

    print(f"{tag}플랫폼 감지: {platform_info['label']}")
    print(f"{tag}{'=' * 40}")

    # Step 0: 배민이면 '배달' 탭 선택
    if platform_key == "baemin":
        platform_mod.select_delivery_tab(serial, tag)

    update_platform_status(status, platform_key, stores_total=top_n)

    collected_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    all_store_data = []
    total_reviews = 0
    done_names = set()
    no_new_count = 0

    print(f"{tag}검색 결과를 스크롤하며 상위 {top_n}개 매장 리뷰 수집...")
    print(f"{tag}{'=' * 40}")

    while len(done_names) < top_n:
        root = dump_ui(serial)
        visible_stores = platform_mod.parse_search_results(root)

        # 아직 처리하지 않은 매장 찾기
        target = None
        for s in visible_stores:
            name = s.get("name", "")
            if name and name not in done_names:
                target = s
                break

        if not target:
            no_new_count += 1
            if no_new_count >= 8:
                print(f"{tag}  더 이상 새 매장 없음 → 종료")
                break
            scroll_down(serial)
            continue

        no_new_count = 0
        store_name = target["name"]
        store_idx = len(done_names) + 1
        print(f"\n{tag}[{store_idx}/{top_n}] {store_name} 리뷰 수집 시작")

        try:
            # 매장 진입
            if not platform_mod.find_store_and_tap(serial, store_name, tag):
                print(f"{tag}  매장 탭 실패 → 건너뜀")
                done_names.add(store_name)
                platform_mod.go_back_to_search(serial, tag)
                continue

            # 리뷰 페이지 진입
            if not platform_mod.enter_reviews(serial, tag):
                print(f"{tag}  리뷰 페이지 진입 실패 → 건너뜀")
                done_names.add(store_name)
                platform_mod.go_back_to_search(serial, tag)
                continue

            time.sleep(2)

            # 리뷰 수집
            reviews = collect_reviews_for_store(serial, platform_mod, max_reviews, tag)

            store_data = {
                "platform": platform_key,
                "keyword": keyword,
                "store_name": store_name,
                "store_rating": target.get("rating", ""),
                "store_review_count": target.get("review_count", ""),
                "collected_at": collected_at,
                "reviews": reviews,
            }
            all_store_data.append(store_data)
            total_reviews += len(reviews)
            done_names.add(store_name)

            # 개별 매장 저장
            safe_name = re.sub(r'[^\w가-힣]', '_', store_name)
            timestamp = datetime.now().strftime("%Y%m%d_%H%M")
            json_path = os.path.join(OUTPUT_DIR, f"{platform_key}_{safe_name}_{timestamp}.json")
            csv_path = os.path.join(OUTPUT_DIR, f"{platform_key}_{safe_name}_{timestamp}.csv")
            save_store_json(store_data, json_path)
            save_store_csv(store_data, csv_path)
            print(f"{tag}  저장: {json_path}")

            # 상태 업데이트
            update_platform_status(status, platform_key,
                                   stores_done=len(done_names), reviews=total_reviews)

        except Exception as e:
            err_msg = f"{store_name}: {e}"
            print(f"{tag}  [에러] {err_msg}")
            error_logger.error(f"[{platform_key}] {err_msg}\n{traceback.format_exc()}")
            add_error(status, store_name, platform_key, str(e))
            done_names.add(store_name)

            try:
                platform_mod.go_back_to_search(serial, tag)
            except Exception:
                pass
            continue

        # 검색 결과로 복귀 (스크롤 위치 유지됨)
        print(f"{tag}  검색 결과로 복귀 중...")
        if not platform_mod.go_back_to_search(serial, tag):
            print(f"{tag}  검색 결과 복귀 실패 → 중단")
            break

    # 전체 통합 저장
    if all_store_data:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M")
        combined = {
            "keyword": keyword,
            "platform": platform_key,
            "collected_at": collected_at,
            "stores": all_store_data,
        }
        combined_path = os.path.join(OUTPUT_DIR, f"{platform_key}_{keyword}_{timestamp}_combined.json")
        save_store_json(combined, combined_path)
        print(f"\n{tag}전체 통합 저장: {combined_path}")

    update_platform_status(status, platform_key,
                           stores_total=top_n, stores_done=len(done_names), reviews=total_reviews)

    print(f"\n{tag}{'=' * 40}")
    print(f"{tag}완료! {len(all_store_data)}개 매장, 총 {sum(len(s['reviews']) for s in all_store_data)}건 리뷰")


def main():
    parser = argparse.ArgumentParser(description="키워드 기반 리뷰 수집")
    parser.add_argument("--keyword", required=True, help="검색 키워드")
    parser.add_argument("--top", type=int, default=10, help="상위 N개 매장 (기본 10)")
    parser.add_argument("--max-reviews", type=int, default=0, help="매장당 최대 리뷰 수 (0=전체)")
    parser.add_argument("--platform", choices=["coupang", "baemin", "all"], default="all",
                        help="플랫폼 선택 (기본 all)")
    args = parser.parse_args()

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # PID 파일 생성
    with open(PID_FILE, "w") as f:
        f.write(str(os.getpid()))

    # 상태 초기화
    status = {
        "status": "running",
        "keyword": args.keyword,
        "top_n": args.top,
        "max_reviews": args.max_reviews,
        "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "finished_at": None,
        "results": {},
        "errors": [],
    }
    save_status(status)

    print("=" * 50)
    print(f"키워드 리뷰 수집기 - '{args.keyword}'")
    print(f"상위 {args.top}개 매장, 매장당 {'전체' if args.max_reviews == 0 else f'{args.max_reviews}개'} 리뷰")
    print("=" * 50)

    devices = get_devices()
    if not devices:
        print("연결된 기기가 없습니다.")
        status["status"] = "failed"
        status["finished_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        save_status(status)
        return

    print(f"연결된 기기: {len(devices)}대")
    for serial in devices:
        model = get_device_model(serial)
        print(f"  {serial} ({model})")
    print()

    threads = []
    for serial in devices:
        platform_info = detect_platform(serial)
        if not platform_info:
            print(f"[{serial}] 플랫폼 감지 실패 → 건너뜀")
            continue

        if args.platform != "all":
            if args.platform == "coupang" and platform_info["platform_key"] != "coupang_eats":
                continue
            if args.platform == "baemin" and platform_info["platform_key"] != "baemin":
                continue

        t = threading.Thread(
            target=collect_keyword,
            args=(serial, args.keyword, args.top, args.max_reviews, status),
        )
        threads.append(t)
        t.start()

    for t in threads:
        t.join()

    # 최종 상태 업데이트
    has_errors = len(status.get("errors", [])) > 0
    status["status"] = "completed" if not has_errors else "completed_with_errors"
    status["finished_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    save_status(status)

    # PID 파일 정리
    if os.path.exists(PID_FILE):
        os.remove(PID_FILE)

    total_stores = sum(r.get("stores_done", 0) for r in status.get("results", {}).values())
    total_reviews = sum(r.get("reviews", 0) for r in status.get("results", {}).values())

    print("\n" + "=" * 50)
    print(f"전체 수집 완료! {total_stores}개 매장, {total_reviews}건 리뷰")
    if has_errors:
        print(f"에러 {len(status['errors'])}건 발생 (data/error.log 참조)")


if __name__ == "__main__":
    main()
