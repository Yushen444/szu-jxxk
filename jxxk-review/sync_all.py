import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import db, sync

SEMESTERS = sys.argv[1:] or ["2026-2027-1"]


def main() -> None:
    db.init_db()
    print(f"同步课程清单...")
    print(f"  课程 {sync.sync_courses()} 门")

    with db.connect() as conn:
        courses = conn.execute(
            "SELECT id, name, semester FROM course WHERE semester IN ({}) ORDER BY name".format(
                ",".join("?" * len(SEMESTERS))
            ),
            SEMESTERS,
        ).fetchall()

    total_ok = total_fail = 0
    for course in courses:
        print(f"\n[{course['name']}] {course['semester']}")
        n = sync.sync_lectures(course["id"])
        print(f"  课次 {n}")

        with db.connect() as conn:
            pending = conn.execute(
                "SELECT media_id, title FROM lecture WHERE course_id = ? AND transcript_state = 'missing'",
                (course["id"],),
            ).fetchall()

        for lec in pending:
            try:
                r = sync.sync_transcript(lec["media_id"])
                mark = "OK" if r["state"] == "ok" else r["state"].upper()
                print(f"  [{mark}] {lec['title']}  {r['segments']} 段 / {r['chars']} 字")
                total_ok += 1
            except Exception as exc:
                print(f"  [FAIL] {lec['title']}  {exc}")
                total_fail += 1

    print(f"\n完成：成功 {total_ok} 节，失败 {total_fail} 节")


if __name__ == "__main__":
    main()
