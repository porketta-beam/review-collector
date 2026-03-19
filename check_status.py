"""수집 상태 확인 스크립트 — /loop에서 호출용"""
import json
import os
import sys

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
STATUS_FILE = os.path.join(DATA_DIR, "status.json")
PID_FILE = os.path.join(DATA_DIR, "pid")


def is_process_alive(pid: int) -> bool:
    """PID가 살아있는지 확인 (Windows)"""
    try:
        import subprocess
        result = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
            capture_output=True, text=True
        )
        return str(pid) in result.stdout
    except Exception:
        return False


def main():
    if not os.path.exists(STATUS_FILE):
        print("상태 파일 없음 (data/status.json)")
        print("수집이 아직 시작되지 않았습니다.")
        sys.exit(1)

    with open(STATUS_FILE, "r", encoding="utf-8") as f:
        status = json.load(f)

    st = status.get("status", "unknown")
    keyword = status.get("keyword", "?")
    started = status.get("started_at", "?")
    finished = status.get("finished_at")
    results = status.get("results", {})
    errors = status.get("errors", [])

    # 프로세스 생존 확인
    pid_alive = False
    pid = None
    if os.path.exists(PID_FILE):
        with open(PID_FILE) as f:
            pid = int(f.read().strip())
        pid_alive = is_process_alive(pid)

    print(f"키워드: {keyword}")
    print(f"상태: {st}" + (f" (PID {pid} 생존)" if pid_alive else ""))
    print(f"시작: {started}")
    if finished:
        print(f"종료: {finished}")
    print()

    total_stores = 0
    total_reviews = 0

    for platform, data in results.items():
        done = data.get("stores_done", 0)
        total = data.get("stores_total", 0)
        reviews = data.get("reviews", 0)
        total_stores += done
        total_reviews += reviews
        pct = f"{done}/{total}" if total else "0/?"
        print(f"  {platform}: 매장 {pct}, 리뷰 {reviews}건")

    print(f"\n  합계: 매장 {total_stores}개, 리뷰 {total_reviews}건")

    if errors:
        print(f"\n  에러 {len(errors)}건:")
        for err in errors[-5:]:  # 최근 5개만 표시
            print(f"    [{err.get('platform')}] {err.get('store')}: {err.get('error')}")

    # 상태 코드
    if st == "completed":
        print("\n수집 완료!")
        sys.exit(0)
    elif st == "completed_with_errors":
        print("\n수집 완료 (일부 에러 발생)")
        sys.exit(0)
    elif st == "failed":
        print("\n수집 실패!")
        sys.exit(2)
    elif st == "running":
        if pid_alive:
            print("\n수집 진행 중...")
            sys.exit(0)
        else:
            print("\n프로세스가 죽었습니다! (PID 파일은 있으나 프로세스 없음)")
            sys.exit(2)
    else:
        print(f"\n알 수 없는 상태: {st}")
        sys.exit(1)


if __name__ == "__main__":
    main()
