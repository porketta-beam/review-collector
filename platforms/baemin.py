"""배달의민족 플랫폼 - 검색결과 파싱, 리뷰 파싱, 네비게이션"""
import re
import time
from xml.etree import ElementTree as ET
from platforms.base import (
    dump_ui, tap, back, scroll_down, wait_for_element,
    parse_bounds, bounds_center, parse_relative_date,
)

PACKAGE = "com.sampleapp"


# --- 페이지 상태 감지 ---

def is_search_results(root: ET.Element) -> bool:
    for node in root.iter("node"):
        rid = node.get("resource-id", "")
        if rid == f"{PACKAGE}:id/searchResultRecyclerView":
            return True
        if rid == f"{PACKAGE}:id/tabLayout":
            return True
    return False


def is_store_detail(root: ET.Element) -> bool:
    """매장 상세 페이지인지 (배달/픽업 탭이 있거나 가게 상세 이미지가 있으면)"""
    for node in root.iter("node"):
        desc = node.get("content-desc", "")
        if desc == "가게 상세 이미지":
            return True
    return False


def is_review_page(root: ET.Element) -> bool:
    for node in root.iter("node"):
        if "님이 작성한 리뷰 더보기" in node.get("content-desc", ""):
            return True
        # 리뷰 페이지 헤더
        text = node.get("text", "")
        if text == "리뷰":
            desc = node.get("content-desc", "")
            if not desc:  # 검색 탭의 "리뷰"가 아닌 페이지 제목
                b = parse_bounds(node.get("bounds", ""))
                if b and b[1] < 250:  # 상단에 있으면 리뷰 페이지 제목
                    return True
    return False


def detect_page(root: ET.Element) -> str:
    if is_review_page(root):
        return "review"
    if is_store_detail(root):
        return "store_detail"
    if is_search_results(root):
        return "search"
    return "unknown"


def ensure_search_results(serial: str) -> bool:
    """검색 결과 페이지인지 확인하고, 아니면 BACK으로 복귀"""
    for _ in range(5):
        root = dump_ui(serial)
        page = detect_page(root)
        if page == "search":
            return True
        if page in ("review", "store_detail", "unknown"):
            back(serial)
    return False


# --- 검색 결과 파싱 ---

def select_delivery_tab(serial: str, tag: str = ""):
    """검색 결과에서 '배달' 탭 선택"""
    root = dump_ui(serial)
    for node in root.iter("node"):
        text = node.get("text", "")
        selected = node.get("selected", "")
        if text.startswith("배달") and selected != "true":
            center = bounds_center(node.get("bounds", ""))
            if center:
                print(f"{tag}  '배달' 탭 선택")
                tap(serial, center[0], center[1])
                time.sleep(2)
                return
        if text.startswith("배달") and selected == "true":
            return  # 이미 선택됨


def parse_search_results(root: ET.Element) -> list[dict]:
    """검색 결과에서 매장 목록 추출 — 카드 기반 파싱

    구조: 전체 너비 clickable View가 매장 카드, 안에 매장명/별점/리뷰수
    """
    stores = []

    # Step 1: 매장 카드 영역 찾기 (전체 너비 clickable View)
    cards = []
    for node in root.iter("node"):
        if node.get("clickable") != "true":
            continue
        b = parse_bounds(node.get("bounds", ""))
        if not b:
            continue
        width = b[2] - b[0]
        height = b[3] - b[1]
        if width >= 1000 and height > 50 and b[1] > 400:
            cards.append(b)

    cards.sort(key=lambda c: c[1])

    if not cards:
        return stores

    # Step 2: 모든 텍스트/desc 노드 수집
    elements = []
    for node in root.iter("node"):
        text = node.get("text", "")
        desc = node.get("content-desc", "")
        b = parse_bounds(node.get("bounds", ""))
        if b and (text or desc):
            elements.append({"text": text, "desc": desc, "bounds": b})

    # Step 3: 각 카드 영역 안의 요소로 매장 정보 추출
    for card in cards:
        cy1, cy2 = card[1], card[3]
        name = None
        rating = None
        review_count = None

        for el in elements:
            ey = el["bounds"][1]
            if ey < cy1 or ey > cy2:
                continue

            # 매장명: content-desc에 쉼표 포함, 왼쪽 영역
            if not name and el["desc"] and "," in el["desc"] and el["bounds"][0] < 400:
                name = el["desc"].split(",")[0].strip()

            # 별점: desc "별점 X.X"
            if not rating and el["desc"].startswith("별점") and len(el["desc"]) < 15:
                m = re.search(r'[\d.]+', el["desc"])
                if m:
                    rating = m.group()

            # 리뷰수: desc "XXX개"
            if not review_count and el["desc"].endswith("개") and len(el["desc"]) < 15:
                m = re.search(r'(\d+)', el["desc"])
                if m:
                    review_count = m.group()

        if name:
            store = {
                "name": name,
                "card_bounds": f"[{card[0]},{card[1]}][{card[2]},{card[3]}]",
            }
            if rating:
                store["rating"] = rating
            if review_count:
                store["review_count"] = review_count
            stores.append(store)

    return stores


# --- 네비게이션 ---

def _find_card_for_store(root: ET.Element, store_name: str):
    """매장명이 포함된 clickable 카드의 중앙 좌표 반환"""
    # 매장명 노드의 Y좌표 찾기
    name_y = None
    for node in root.iter("node"):
        desc = node.get("content-desc", "")
        if desc.startswith(store_name):
            b = parse_bounds(node.get("bounds", ""))
            if b:
                name_y = (b[1] + b[3]) // 2
                break

    if name_y is None:
        return None

    # 해당 Y좌표를 포함하는 clickable 카드 찾기
    for node in root.iter("node"):
        if node.get("clickable") != "true":
            continue
        b = parse_bounds(node.get("bounds", ""))
        if not b:
            continue
        width = b[2] - b[0]
        if width >= 1000 and b[1] <= name_y <= b[3]:
            return ((b[0] + b[2]) // 2, (b[1] + b[3]) // 2)

    return None


def find_store_and_tap(serial: str, store_name: str, tag: str = "") -> bool:
    """검색 결과에서 매장 찾아서 탭 + 매장 상세 확인"""
    if not ensure_search_results(serial):
        return False

    for attempt in range(10):
        root = dump_ui(serial)
        center = _find_card_for_store(root, store_name)
        if center:
            tap(serial, center[0], center[1])
            time.sleep(3)
            root2 = dump_ui(serial)
            page = detect_page(root2)
            if page == "store_detail":
                return True
            if page == "search":
                continue  # 탭 실패, 다시 시도
            return True
        scroll_down(serial)
    return False


def enter_reviews(serial: str, tag: str = "") -> bool:
    """매장 상세에서 리뷰 페이지 진입 (평점 영역 우선, 리뷰 카드 fallback)"""
    root = dump_ui(serial)
    page = detect_page(root)

    if page == "review":
        _ensure_sort_latest(serial)
        return True
    if page == "search":
        return False

    # 방법 1: 매장 상단 평점 영역 (짧은 "별점 X.X점" desc)
    from platforms.base import adb_cmd
    for scroll_attempt in range(3):
        root = dump_ui(serial)
        for node in root.iter("node"):
            desc = node.get("content-desc", "")
            if re.match(r'별점 [\d.]+점$', desc) and len(desc) < 15:
                center = bounds_center(node.get("bounds", ""))
                if center:
                    tap(serial, center[0], center[1])
                    time.sleep(2)
                    root2 = dump_ui(serial)
                    if is_review_page(root2):
                        _ensure_sort_latest(serial)
                        return True
        # 위로 스크롤해서 평점 찾기
        adb_cmd(["shell", "input", "swipe", "500", "600", "500", "1800", "300"], serial)
        time.sleep(0.5)

    # 방법 2: 리뷰 카드 탭 (clickable + "별점 N점" 포함 긴 desc)
    for scroll_attempt in range(5):
        root = dump_ui(serial)
        for node in root.iter("node"):
            desc = node.get("content-desc", "")
            if ("별점" in desc and "점" in desc
                    and node.get("clickable") == "true"
                    and len(desc) > 15):
                center = bounds_center(node.get("bounds", ""))
                if center:
                    tap(serial, center[0], center[1])
                    time.sleep(2)
                    root2 = dump_ui(serial)
                    if is_review_page(root2):
                        _ensure_sort_latest(serial)
                        return True
                    break
        scroll_down(serial)

    return False


def _ensure_sort_latest(serial: str):
    """리뷰 정렬을 '최신순'으로 변경"""
    root = dump_ui(serial)

    # 현재 정렬 상태 확인
    for node in root.iter("node"):
        text = node.get("text", "")
        if text == "최신순":
            return  # 이미 최신순
        if text in ("추천순", "별점높은순", "별점낮은순"):
            print(f"  정렬 변경: {text!r} → 최신순")
            center = bounds_center(node.get("bounds", ""))
            if center:
                tap(serial, center[0], center[1])
                time.sleep(1)
                root2 = dump_ui(serial)
                for n2 in root2.iter("node"):
                    if n2.get("text") == "최신순":
                        c = bounds_center(n2.get("bounds", ""))
                        if c:
                            tap(serial, c[0], c[1])
                            time.sleep(2)
                            return
            break


# --- 리뷰 파싱 ---

def parse_reviews(root: ET.Element) -> list[dict]:
    """리뷰 페이지에서 리뷰 추출 (사장님 답글 포함)"""
    nodes = []
    for node in root.iter("node"):
        text = node.get("text", "")
        desc = node.get("content-desc", "")
        if not text and not desc:
            continue
        b = parse_bounds(node.get("bounds", ""))
        if not b:
            continue
        nodes.append({
            "text": text,
            "desc": desc,
            "bounds": b,
            "class": node.get("class", ""),
            "clickable": node.get("clickable", ""),
        })

    nodes.sort(key=lambda n: (n["bounds"][1], n["bounds"][0]))

    reviews = []
    current = None

    for n in nodes:
        desc = n["desc"]
        text = n["text"]

        if "님이 작성한 리뷰 더보기" in desc:
            if current and current.get("content"):
                reviews.append(current)
            current = {"reviewer": text}
            continue

        if current is None:
            continue

        if text.startswith("리뷰 ") and "reviewer_info" not in current:
            current["reviewer_info"] = text
            continue

        if text.startswith("평균별점"):
            existing = current.get("reviewer_info", "")
            current["reviewer_info"] = f"{existing} ∙ {text}" if existing else text
            continue

        if re.match(r'별점 \d+점', desc) and "rating" not in current:
            m = re.search(r'(\d+)', desc)
            if m:
                current["rating"] = int(m.group())
            continue

        if "리뷰 등록" in desc and "date_raw" not in current:
            current["date_raw"] = text
            date_part = text.split(",")[0].strip()
            current["date"] = parse_relative_date(date_part)
            continue

        if "리뷰 작성자의 주문메뉴" in desc:
            menu = desc.replace("리뷰 작성자의 주문메뉴 ", "")
            current.setdefault("menus", []).append(menu)
            continue

        if text == "사장님" and "owner_reply" not in current:
            current["_owner_state"] = "date_next"
            continue

        if current.get("_owner_state") == "date_next" and text:
            current["owner_reply_date_raw"] = text
            current["owner_reply_date"] = parse_relative_date(text)
            current["_owner_state"] = "content_next"
            continue

        if current.get("_owner_state") == "content_next" and text:
            current["owner_reply"] = text
            current.pop("_owner_state", None)
            continue

        if (len(text) > 5 and "content" not in current
                and not current.get("_owner_state")
                and not text.startswith("리뷰 ")
                and not text.startswith("평균별점")
                and text != "사장님"):
            current["content"] = text
            continue

    if current and current.get("content"):
        reviews.append(current)

    for r in reviews:
        r.pop("_owner_state", None)

    return reviews


def go_back_to_search(serial: str, tag: str = "") -> bool:
    """검색 결과로 복귀 (페이지 상태 확인하며)"""
    return ensure_search_results(serial)
