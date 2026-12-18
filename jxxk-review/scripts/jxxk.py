import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import cache, db, export, media, sync
from app.auth import AuthError, refresh_token, token_status
from app.upstream import get_stream_urls


def cmd_status(_args):
    with db.connect() as conn:
        lectures = conn.execute("SELECT COUNT(*) FROM lecture").fetchone()[0]
        ok = conn.execute("SELECT COUNT(*) FROM lecture WHERE transcript_state='ok'").fetchone()[0]
        segments = conn.execute("SELECT COUNT(*) FROM segment").fetchone()[0]
        chars = conn.execute("SELECT COALESCE(SUM(transcript_chars),0) FROM lecture").fetchone()[0]
        courses = conn.execute("SELECT COUNT(*) FROM course").fetchone()[0]
    ts = token_status()
    st = cache.stats()
    print(json.dumps({
        "courses": courses,
        "lectures": lectures,
        "transcripts_ok": ok,
        "segments": segments,
        "chars": chars,
        "token": ts,
        "cache": st,
    }, ensure_ascii=False, indent=1))


def cmd_token(_args):
    try:
        token = refresh_token()
    except AuthError as exc:
        print(f"失败：{exc}", file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, **token_status(), "token_tail": token[-8:]}, ensure_ascii=False, indent=1))
    return 0


def cmd_sync_courses(_args):
    print(json.dumps({"synced": sync.sync_courses()}, ensure_ascii=False))
    return 0


def cmd_sync_lectures(args):
    print(json.dumps({"synced": sync.sync_lectures(args.course_id)}, ensure_ascii=False))
    return 0


def cmd_sync_transcripts(args):
    with db.connect() as conn:
        if args.course_id == "all":
            rows = conn.execute(
                "SELECT DISTINCT course_id FROM lecture WHERE transcript_state IN ('missing','thin')"
            ).fetchall()
            course_ids = [r["course_id"] for r in rows]
        else:
            course_ids = [args.course_id]

    done = 0
    for cid in course_ids:
        with db.connect() as conn:
            pending = conn.execute(
                "SELECT media_id, title FROM lecture WHERE course_id = ? AND transcript_state IN ('missing','thin') ORDER BY start_time",
                (cid,),
            ).fetchall()
        for lec in pending:
            try:
                r = sync.sync_transcript(lec["media_id"])
                print(f"[{r['state']}] {lec['title']}  {r['segments']} 段 / {r['chars']} 字", flush=True)
                done += 1
            except AuthError as exc:
                print(f"失败：{exc}", file=sys.stderr)
                return 1
    print(json.dumps({"synced": done}, ensure_ascii=False))
    return 0


def cmd_search(args):
    terms = [t for t in args.keyword.split() if t]
    where = " AND ".join("s.text LIKE ?" for _ in terms)
    params = [f"%{t}%" for t in terms] + [args.limit]
    with db.connect() as conn:
        rows = conn.execute(f"""
            SELECT s.media_id, s.begin_sec, s.text, l.title, l.start_time, c.name AS course_name
            FROM segment s
            JOIN lecture l ON l.media_id = s.media_id
            JOIN course c ON c.id = l.course_id
            WHERE {where}
            ORDER BY s.media_id, s.begin_sec LIMIT ?
        """, params).fetchall()
    for r in rows:
        m, s = divmod(r["begin_sec"], 60)
        h, m = divmod(m, 60)
        ts = f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
        print(f"{r['course_name']} | {r['title']} | {ts} | {r['text'][:100]}")
    print(f"共 {len(rows)} 条")
    return 0


def cmd_gaps(_args):
    with db.connect() as conn:
        rows = conn.execute("""
            SELECT c.name AS course_name, COUNT(*) AS n
            FROM lecture l JOIN course c ON c.id = l.course_id
            WHERE l.transcript_state != 'ok'
            GROUP BY c.id ORDER BY n DESC
        """).fetchall()
    for r in rows:
        print(f"{r['course_name']}  {r['n']} 节")
    return 0


def cmd_export(args):
    text = export.render_lecture_md(args.media_id)
    if text is None:
        print("课次不存在", file=sys.stderr)
        return 1
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"已写入 {args.out} ({len(text)} 字符)")
    else:
        print(text)
    return 0


def cmd_export_course(args):
    text = export.render_course_md(args.course_id)
    if text is None:
        print("课程不存在", file=sys.stderr)
        return 1
    out = Path(args.out) if args.out else Path(f"{args.course_id}.md")
    out.write_text(text, encoding="utf-8")
    print(f"已写入 {out} ({len(text)} 字符)")
    return 0


def cmd_audio(args):
    t = time.time()
    p = media.extract_audio(args.media_id)
    print(json.dumps({"path": str(p), "bytes": p.stat().st_size, "seconds": round(time.time() - t, 1)}, ensure_ascii=False))
    return 0


def cmd_streams(args):
    try:
        urls = get_stream_urls(args.media_id)
    except AuthError as exc:
        print(f"失败：{exc}", file=sys.stderr)
        return 1
    print(json.dumps(urls, ensure_ascii=False, indent=1))
    return 0


def cmd_cache(args):
    if args.clear:
        if args.clear not in ("video", "audio"):
            print("只能清空 video 或 audio", file=sys.stderr)
            return 1
        print(json.dumps({"freed": cache.clear(args.clear)}, ensure_ascii=False))
    else:
        print(json.dumps(cache.stats(), ensure_ascii=False, indent=1))
    return 0


def main():
    db.init_db()
    parser = argparse.ArgumentParser(prog="jxxk", description="深大录播复习台命令行助手")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="查看课程、文字稿、凭证、缓存状态").set_defaults(func=cmd_status)
    sub.add_parser("token", help="通过 Tabbit 刷新凭证").set_defaults(func=cmd_token)
    sub.add_parser("sync-courses", help="同步课程列表").set_defaults(func=cmd_sync_courses)

    p = sub.add_parser("sync-lectures", help="同步某门课的课次")
    p.add_argument("course_id")
    p.set_defaults(func=cmd_sync_lectures)

    p = sub.add_parser("sync-transcripts", help="同步文字稿，course_id 或 all")
    p.add_argument("course_id", nargs="?", default="all")
    p.set_defaults(func=cmd_sync_transcripts)

    p = sub.add_parser("search", help="全文检索文字稿")
    p.add_argument("keyword")
    p.add_argument("--limit", type=int, default=40)
    p.set_defaults(func=cmd_search)

    sub.add_parser("gaps", help="列出没有文字稿的课程").set_defaults(func=cmd_gaps)

    p = sub.add_parser("export", help="导出单节课 Markdown")
    p.add_argument("media_id")
    p.add_argument("--out")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("export-course", help="导出整门课 Markdown")
    p.add_argument("course_id")
    p.add_argument("--out")
    p.set_defaults(func=cmd_export_course)

    p = sub.add_parser("audio", help="提取单节课音频")
    p.add_argument("media_id")
    p.set_defaults(func=cmd_audio)

    p = sub.add_parser("streams", help="查看课次播放地址")
    p.add_argument("media_id")
    p.set_defaults(func=cmd_streams)

    p = sub.add_parser("cache", help="查看或清空缓存")
    p.add_argument("--clear", choices=["video", "audio"])
    p.set_defaults(func=cmd_cache)

    args = parser.parse_args()
    try:
        sys.exit(args.func(args) or 0)
    except AuthError as exc:
        print(f"失败：{exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
