"""쿠팡이츠 플랫폼 - 검색결과 파싱, 리뷰 파싱, 네비게이션"""
import re
import time
from xml.etree import ElementTree as ET
from platforms.base import (
    dump_ui, tap, back, scroll_down, wait_for_element,
    parse_bounds, bounds_center, parse_relative_date, estimate_rating_from_bounds,
)

PACKAGE = "com.coupang.mobile.eats"
PREFIX = f"{PACKAGE}:id/"


def _rid(root: ET.Element, resource_id: str):
    full_id = PREFIX + resource_id
    for node in root.iter("node"):
        if node.get("resource-id") == full_id:
            return node
    return None


def _rid_all(root: ET.Element, resource_id: str):
    full_id = PREFIX + resource_id
    return [n for n in root.iter("node") if n.get("resource-id") == full_id]


# --- 페이지 상태 감지 ---

def is_search_results(root: ET.Element) -> bool:
    return _rid(root, "searchBarTextView") is not None


def is_store_detail(root: ET.Element) -> bool:
    """매장 상세 페이지 (메뉴/주문 화면)"""
    # storeNameView 또는 reviewView 또는 orderTabs가 있으면 매장 상세
    return (_rid(root, "storeNameView") is not None
            or _rid(root, "reviewView") is not None
            or _rid(root, "orderTabs") is not None
            or _rid(root, "tabLayout") is not None)


def is_review_page(root: ET.Element) -> bool:
    """리뷰 목록 페이지"""
    return (_rid(root, "reviewTitleTextView") is not None
            or (_rid(root, "reviewWriter") is not None
                and _rid(root, "sortingContainer") is not None))


def is_sort_dropdown(root: ET.Element) -> bool:
    """정렬 드롭다운이 열려있는 상태"""
    for node in root.iter("node"):
        if node.get("text") == "리뷰 정렬":
            return True
    return False


def detect_page(root: ET.Element) -> str:
    if is_sort_dropdown(root):
        return "sort_dropdown"
    if is_review_page(root):
        return "review"
    if is_store_detail(root):
        return "store_detail"
    if is_search_results(root):
        return "search"
    return "unknown"


def _check_page(serial: str, tag: str = "") -> str:
    """현재 페이지 감지 + 로그 출력"""
    root = dump_ui(serial)
    page = detect_page(root)
    print(f"{tag}  [페이지 확인] {page}")
    return page


def ensure_search_results(serial: str, tag: str = "") -> bool:
    """검색 결과 페이지인지 확인하고, 아니면 BACK으로 복귀"""
    for i in range(5):
        root = dump_ui(serial)
        page = detect_page(root)
        if page == "search":
            return True
        print(f"{tag}  [복귀 시도 {i+1}/5] 현재: {page} → BACK")
        back(serial)
    return False


# --- 검색 결과 파싱 ---

def parse_search_results(root: ET.Element) -> list[dict]:
    stores = []
    name_nodes = _rid_all(root, "nameView")

    for name_node in name_nodes:
        store_name = name_node.get("text", "")
        if not store_name:
            continue

        name_bounds = parse_bounds(name_node.get("bounds", ""))
        if not name_bounds:
            continue
        name_y = name_bounds[1]

        store = {"name": store_name, "name_bounds": name_node.get("bounds", "")}

        for node in root.iter("node"):
            rid = node.get("resource-id", "")
            nb = parse_bounds(node.get("bounds", ""))
            if not nb or abs(nb[1] - name_y) > 300:
                continue

            if rid == PREFIX + "reviewRatingView":
                store["rating"] = node.get("text", "")
            elif rid == PREFIX + "reviewCountView":
                store["review_count"] = node.get("text", "").strip("()")
            elif rid == PREFIX + "adMark":
                store["is_ad"] = True

        stores.append(store)

    return stores


# --- 네비게이션 ---

def find_store_and_tap(serial: str, store_name: str, tag: str = "") -> bool:
    """검색 결과에서 매장 찾아서 탭 → 매장 상세 도달 확인"""
    # 검색 결과 페이지인지 확인
    if not ensure_search_results(serial, tag):
        print(f"{tag}  검색 결과 페이지가 아님")
        return False

    for attempt in range(10):
        root = dump_ui(serial)
        page = detect_page(root)
        if page != "search":
            print(f"{tag}  [경고] 검색 결과가 아닌 페이지: {page}")
            ensure_search_results(serial, tag)
            continue

        # 매장명 검색
        for node in root.iter("node"):
            if node.get("resource-id") == PREFIX + "nameView" and node.get("text") == store_name:
                center = bounds_center(node.get("bounds", ""))
                if not center:
                    continue

                print(f"{tag}  매장 발견: {store_name} @ ({center[0]}, {center[1]})")
                tap(serial, center[0], center[1])
                time.sleep(3)

                # 매장 상세 도달 확인
                root2 = dump_ui(serial)
                page2 = detect_page(root2)
                print(f"{tag}  [탭 후 페이지] {page2}")

                if page2 == "store_detail":
                    return True
                if page2 == "review":
                    return True  # 바로 리뷰로 갔으면 OK
                if page2 == "search":
                    print(f"{tag}  아직 검색 결과 → 재시도")
                    continue
                # unknown이면 잠시 대기 후 다시 확인
                time.sleep(2)
                root3 = dump_ui(serial)
                page3 = detect_page(root3)
                if page3 in ("store_detail", "review"):
                    return True
                print(f"{tag}  [재확인] {page3} → 복귀 시도")
                ensure_search_results(serial, tag)
                continue

        # 매장 못 찾으면 스크롤
        print(f"{tag}  매장 못 찾음 → 스크롤 ({attempt+1}/10)")
        scroll_down(serial)

    return False


def enter_reviews(serial: str, tag: str = "") -> bool:
    """매장 상세에서 리뷰 페이지 진입"""
    root = dump_ui(serial)
    page = detect_page(root)
    print(f"{tag}  [enter_reviews] 시작 페이지: {page}")

    if page == "review":
        _ensure_sort_latest(serial, tag)
        return True

    if page == "search":
        print(f"{tag}  [오류] 매장 상세가 아닌 검색 결과")
        return False

    if page == "sort_dropdown":
        # 드롭다운이 열려있으면 닫기
        back(serial)
        time.sleep(1)

    # 매장 상세에서 reviewView 찾기 (스크롤 포함)
    for scroll_attempt in range(5):
        root = dump_ui(serial)
        node = _rid(root, "reviewView")
        if node is not None:
            center = bounds_center(node.get("bounds", ""))
            if center:
                print(f"{tag}  reviewView 발견 @ ({center[0]}, {center[1]}) → 탭")
                tap(serial, center[0], center[1])
                time.sleep(3)

                # 리뷰 페이지 도달 확인
                root2 = dump_ui(serial)
                page2 = detect_page(root2)
                print(f"{tag}  [탭 후 페이지] {page2}")

                if page2 == "review":
                    _ensure_sort_latest(serial, tag)
                    return True
                if page2 == "sort_dropdown":
                    # 드롭다운이 열렸으면 닫고 다시
                    back(serial)
                    time.sleep(1)
                    continue
                if page2 == "store_detail":
                    # 아직 매장 상세면 로딩 대기
                    time.sleep(3)
                    root3 = dump_ui(serial)
                    if is_review_page(root3):
                        _ensure_sort_latest(serial, tag)
                        return True
                    continue
                # 기타
                print(f"{tag}  [경고] 예상 외 페이지: {page2}")
                continue

        # reviewView가 안 보이면 위로 스크롤 (매장 상단으로)
        from platforms.base import adb_cmd
        adb_cmd(["shell", "input", "swipe", "500", "600", "500", "1800", "300"], serial)
        time.sleep(1)

    print(f"{tag}  reviewView를 찾을 수 없음")
    return False


def _ensure_sort_latest(serial: str, tag: str = ""):
    """리뷰 정렬을 '최신순'으로 변경"""
    root = dump_ui(serial)
    sort_node = _rid(root, "sortedOption")
    if not sort_node:
        return
    current = sort_node.get("text", "")
    if current == "최신순":
        return

    print(f"{tag}  정렬 변경: {current!r} → 최신순")

    sort_container = _rid(root, "sortingContainer")
    if not sort_container:
        return
    center = bounds_center(sort_container.get("bounds", ""))
    if not center:
        return
    tap(serial, center[0], center[1])
    time.sleep(2)

    # 드롭다운 열림 확인
    root2 = dump_ui(serial)
    for node in root2.iter("node"):
        rid = node.get("resource-id", "")
        if node.get("text") == "최신순" and "optionName" in rid:
            c = bounds_center(node.get("bounds", ""))
            if c:
                tap(serial, c[0], c[1])
                time.sleep(2)
                return

    # fallback
    for node in root2.iter("node"):
        if node.get("text") == "최신순":
            c = bounds_center(node.get("bounds", ""))
            if c:
                tap(serial, c[0], c[1])
                time.sleep(2)
                return


# --- 리뷰 파싱 ---

def parse_reviews(root: ET.Element) -> list[dict]:
    """리뷰 페이지에서 리뷰 추출 (사장님 답글 포함)"""
    reviews = []

    for node in root.iter("node"):
        if node.get("class") != "android.widget.LinearLayout":
            continue

        review_data = {}
        has_review = False

        for child in node.iter("node"):
            rid = child.get("resource-id", "")

            if rid == PREFIX + "reviewWriter":
                review_data["reviewer"] = child.get("text", "")
                has_review = True
            elif rid == PREFIX + "writerReviewRating":
                review_data["reviewer_info"] = child.get("text", "")
            elif rid == PREFIX + "reviewRating":
                review_data["rating"] = estimate_rating_from_bounds(child.get("bounds", ""))
            elif rid == PREFIX + "reviewDate":
                raw = child.get("text", "")
                review_data["date_raw"] = raw
                review_data["date"] = parse_relative_date(raw)
            elif rid == PREFIX + "reviewContent":
                review_data["content"] = child.get("text", "")
            elif rid == PREFIX + "buttonTextView":
                review_data.setdefault("menus", []).append(child.get("text", ""))
            elif rid == PREFIX + "reorderCount":
                review_data["reorder_count"] = child.get("text", "")
            elif rid == PREFIX + "merchantReplyDate":
                review_data["owner_reply_date"] = child.get("text", "")
                review_data["owner_reply_date_raw"] = child.get("text", "")
            elif rid == PREFIX + "merchantReplyContent":
                review_data["owner_reply"] = child.get("text", "")

        if has_review and review_data.get("content"):
            reviews.append(review_data)

    return reviews


def get_store_name_from_review_page(root: ET.Element) -> str:
    node = _rid(root, "storeTitleTextView")
    return node.get("text", "unknown") if node else "unknown"


def go_back_to_search(serial: str, tag: str = "") -> bool:
    """검색 결과로 복귀 (페이지 상태 확인하며)"""
    return ensure_search_results(serial, tag)
