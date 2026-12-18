from . import db


def _ts(sec: int) -> str:
    h, rem = divmod(int(sec), 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def render_lecture_md(media_id: str) -> str | None:
    with db.connect() as conn:
        row = conn.execute(
            "SELECT l.*, c.name AS course_name FROM lecture l JOIN course c ON c.id = l.course_id WHERE l.media_id = ?",
            (media_id,),
        ).fetchone()
        if not row:
            return None
        segments = conn.execute(
            "SELECT begin_sec, end_sec, speaker, text FROM segment WHERE media_id = ? ORDER BY begin_sec",
            (media_id,),
        ).fetchall()

    lines = [f"# {row['title']}", "", f"- 课程：{row['course_name']}", f"- 时间：{row['start_time'] or ''}", ""]
    lines += ["## 文字稿", ""]
    for seg in segments:
        if seg["speaker"] and "学生" in seg["speaker"]:
            continue
        lines.append(f"**[{_ts(seg['begin_sec'])}]** {seg['text']}")
        lines.append("")
    return "\n".join(lines)


def render_course_md(course_id: str) -> str | None:
    with db.connect() as conn:
        course = conn.execute("SELECT * FROM course WHERE id = ?", (course_id,)).fetchone()
        if not course:
            return None
        lectures = conn.execute(
            "SELECT media_id, title, start_time FROM lecture WHERE course_id = ? ORDER BY start_time",
            (course_id,),
        ).fetchall()
        parts = [f"# {course['name']}", "", f"- 学期：{course['semester'] or ''}", f"- 教师：{course['teacher'] or ''}", ""]
        for lec in lectures:
            parts += [f"## {lec['title']}", ""]
            segs = conn.execute(
                "SELECT begin_sec, speaker, text FROM segment WHERE media_id = ? ORDER BY begin_sec",
                (lec["media_id"],),
            ).fetchall()
            if not segs:
                parts += ["_暂无文字稿_", ""]
                continue
            for seg in segs:
                if seg["speaker"] and "学生" in seg["speaker"]:
                    continue
                parts.append(f"**[{seg['begin_sec'] // 60}:{seg['begin_sec'] % 60:02d}]** {seg['text']}")
                parts.append("")
    return "\n".join(parts)
