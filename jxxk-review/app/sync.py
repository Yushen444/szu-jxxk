import re
from datetime import datetime

from . import db, upstream


def parse_time(text: str) -> int:
    parts = [int(x) for x in text.split(":")]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return int(parts[0])


def merge_chunks(chunks: list[dict], gap_seconds: int = 3, max_chars: int = 260) -> list[dict]:
    merged: list[dict] = []
    current = None
    for chunk in chunks:
        text = (chunk.get("content") or "").strip()
        if not text:
            continue
        begin = chunk["beginSec"]
        end = chunk["endSec"]
        speaker = chunk.get("speakerText") or "未知"
        same_run = (
            current
            and current["speaker"] == speaker
            and begin - current["end_sec"] <= gap_seconds
            and len(current["text"]) + len(text) <= max_chars
        )
        if same_run:
            current["text"] += text
            current["end_sec"] = end
        else:
            if current:
                merged.append(current)
            current = {"speaker": speaker, "begin_sec": begin, "end_sec": end, "text": text}
    if current:
        merged.append(current)
    return merged


def sync_courses() -> int:
    courses = upstream.list_courses()
    with db.connect() as conn:
        for c in courses:
            conn.execute(
                "INSERT INTO course (id, name, semester, teacher, section, resource_count) "
                "VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                "name=excluded.name, semester=excluded.semester, teacher=excluded.teacher, "
                "section=excluded.section, resource_count=excluded.resource_count",
                (c["id"], c["name"], c["semester"], c["teacher"], c["section"], c["resource_count"]),
            )
    return len(courses)


def sync_lectures(course_id: str) -> int:
    lectures = upstream.list_lectures(course_id)
    with db.connect() as conn:
        for lec in lectures:
            if not lec["media_id"]:
                continue
            conn.execute(
                "INSERT INTO lecture (media_id, course_id, title, start_time, has_video) "
                "VALUES (?,?,?,?,1) ON CONFLICT(media_id) DO UPDATE SET "
                "course_id=excluded.course_id, title=excluded.title, start_time=excluded.start_time",
                (lec["media_id"], course_id, lec["title"], lec["start_time"]),
            )
    return len([x for x in lectures if x["media_id"]])


def sync_transcript(media_id: str) -> dict:
    chunks = upstream.get_all_transcript(media_id)
    merged = merge_chunks(chunks)
    chars = sum(len(s["text"]) for s in merged)
    with db.connect() as conn:
        conn.execute("DELETE FROM segment WHERE media_id = ?", (media_id,))
        for seg in merged:
            conn.execute(
                "INSERT INTO segment (media_id, begin_sec, end_sec, speaker, text) VALUES (?,?,?,?,?)",
                (media_id, seg["begin_sec"], seg["end_sec"], seg["speaker"], seg["text"]),
            )
        state = "ok" if chars > 500 else ("empty" if not chunks else "thin")
        conn.execute(
            "UPDATE lecture SET transcript_state = ?, transcript_chars = ? WHERE media_id = ?",
            (state, chars, media_id),
        )
    return {"media_id": media_id, "chunks": len(chunks), "segments": len(merged), "chars": chars, "state": state}


def sync_all_transcripts(course_id: str, progress=None) -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT media_id FROM lecture WHERE course_id = ? AND transcript_state IN ('missing','thin') ORDER BY start_time",
            (course_id,),
        ).fetchall()
    results = []
    for row in rows:
        result = sync_transcript(row["media_id"])
        results.append(result)
        if progress:
            progress(result)
    return results


def sync_stream_urls(media_id: str) -> dict[str, str]:
    urls = upstream.get_stream_urls(media_id)
    with db.connect() as conn:
        conn.execute("UPDATE lecture SET stream_urls = ? WHERE media_id = ?",
                     (__import__("json").dumps(urls), media_id))
    return urls


def ensure_duration(media_id: str) -> int | None:
    with db.connect() as conn:
        row = conn.execute("SELECT duration FROM lecture WHERE media_id = ?", (media_id,)).fetchone()
    if row and row["duration"]:
        return row["duration"]
    return None
