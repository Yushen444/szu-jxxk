import re
import subprocess
from urllib.parse import quote

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import auth, cache, db, export, media, upstream
from .auth import AuthError, refresh_token, token_status
from .sync import sync_courses, sync_lectures, sync_transcript, sync_all_transcripts

app = FastAPI(title="深大录播本地复习台")

STATIC_DIR = __import__("pathlib").Path(__file__).resolve().parent / "static"


@app.on_event("startup")
def startup() -> None:
    db.init_db()


# ---------- 课程与课次 ----------

@app.get("/api/courses")
def api_courses():
    with db.connect() as conn:
        rows = conn.execute("""
            SELECT c.*,
                   (SELECT COUNT(*) FROM lecture l WHERE l.course_id = c.id) AS lecture_count,
                   (SELECT COUNT(*) FROM lecture l WHERE l.course_id = c.id AND l.transcript_state = 'ok') AS transcript_ok
            FROM course c ORDER BY c.semester DESC, c.name
        """).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/sync/courses")
def api_sync_courses():
    return {"synced": sync_courses()}


@app.post("/api/sync/lectures/{course_id}")
def api_sync_lectures(course_id: str):
    return {"synced": sync_lectures(course_id)}


@app.get("/api/courses/{course_id}/lectures")
def api_lectures(course_id: str):
    with db.connect() as conn:
        rows = conn.execute("""
            SELECT l.*, COALESCE(p.position_sec, 0) AS position
            FROM lecture l
            LEFT JOIN progress p ON p.media_id = l.media_id
            WHERE l.course_id = ?
            ORDER BY l.start_time
        """, (course_id,)).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/sync/transcript/{media_id}")
def api_sync_transcript(media_id: str):
    return sync_transcript(media_id)


@app.post("/api/sync/transcripts/{course_id}")
def api_sync_transcripts(course_id: str):
    return {"results": sync_all_transcripts(course_id)}


# ---------- 单节课 ----------

@app.get("/api/lectures/{media_id}")
def api_lecture(media_id: str):
    with db.connect() as conn:
        row = conn.execute(
            "SELECT l.*, c.name AS course_name FROM lecture l JOIN course c ON c.id = l.course_id WHERE l.media_id = ?",
            (media_id,),
        ).fetchone()
        if not row:
            raise HTTPException(404, "课次不存在")
        segments = conn.execute(
            "SELECT begin_sec, end_sec, speaker, text FROM segment WHERE media_id = ? ORDER BY begin_sec",
            (media_id,),
        ).fetchall()
        prog = conn.execute(
            "SELECT position_sec FROM progress WHERE media_id = ?", (media_id,)
        ).fetchone()
    return {
        **dict(row),
        "segments": [dict(s) for s in segments],
        "position": prog["position_sec"] if prog else 0,
    }


@app.get("/api/lectures/{media_id}/streams")
def api_streams(media_id: str):
    try:
        return upstream.get_stream_urls(media_id)
    except AuthError as exc:
        raise HTTPException(401, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, f"获取播放地址失败: {exc}") from exc


# ---------- 凭证 ----------

@app.get("/api/token")
def api_token_status():
    return {**token_status(), "tabbit": auth._tabbit_cli() is not None}


@app.post("/api/token")
def api_token_refresh():
    try:
        token = refresh_token()
    except AuthError as exc:
        raise HTTPException(401, str(exc)) from exc
    return {"ok": True, **token_status(), "token_tail": token[-8:]}


class TokenIn(BaseModel):
    token: str


@app.post("/api/token/manual")
def api_token_manual(body: TokenIn):
    try:
        status = auth.set_manual_token(body.token)
    except AuthError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True, **status}


# ---------- 代理：分片与播放清单 ----------

PROXY_PREFIX = "/proxy/"


def _absolutize(target: str, base_url: str) -> str:
    origin = httpx.URL(base_url).copy_with(path="", query=None).__str__().rstrip("/")
    if target.startswith("http"):
        return target
    if target.startswith("/"):
        return f"{origin}{target}"
    return f"{base_url.rsplit('/', 1)[0]}/{target}"


def _rewrite_playlist(text: str, base_url: str, kind: str) -> str:
    """把 m3u8 里的相对分片地址和密钥地址改写为本地代理地址。"""

    def repl(match: re.Match) -> str:
        absolute = _absolutize(match.group(1), base_url)
        route = "key" if "decryptKey" in absolute else kind
        return f'URI="{PROXY_PREFIX}{route}?u={quote(absolute, safe="")}"'

    text = re.sub(r'URI="([^"]+)"', repl, text)

    out_lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            out_lines.append(f"{PROXY_PREFIX}{kind}?u={quote(_absolutize(stripped, base_url), safe='')}")
        else:
            out_lines.append(line)
    return "\n".join(out_lines) + "\n"


@app.get("/proxy/{kind}")
def proxy(kind: str, u: str = Query(...), request: Request = None):
    if kind not in ("video", "audio", "key"):
        raise HTTPException(400, "未知缓存类型")

    if kind == "key":
        with httpx.Client(timeout=30, follow_redirects=True) as c:
            r = c.get(u)
            if r.status_code >= 400:
                raise HTTPException(502, f"密钥请求失败: 上游返回 {r.status_code}")
            return Response(content=r.content, media_type="application/octet-stream",
                            headers={"Access-Control-Allow-Origin": "*"})

    cached = cache.read("video", u)
    if cached is not None:
        return Response(content=cached, media_type="video/mp4",
                        headers={"X-Cache": "HIT"})

    with httpx.Client(timeout=120, follow_redirects=True) as c:
        r = c.get(u)
        if r.status_code >= 400:
            raise HTTPException(502, f"分片请求失败: 上游返回 {r.status_code}，播放地址签名可能已过期，请重新打开课次")
        body = r.content
        ctype = r.headers.get("content-type", "application/octet-stream")

    if u.split("?")[0].endswith(".m3u8"):
        return Response(content=_rewrite_playlist(body.decode("utf-8"), u, kind).encode("utf-8"),
                        media_type="application/vnd.apple.mpegurl", headers={"X-Cache": "MISS"})

    cache.write("video", u, body)
    cache.enforce_limit()
    return Response(content=body, media_type=ctype, headers={"X-Cache": "MISS"})


@app.get("/api/playlist/{media_id}")
def api_playlist(media_id: str, stream: str = "PC"):
    try:
        urls = upstream.get_stream_urls(media_id)
    except AuthError as exc:
        raise HTTPException(401, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, f"获取播放地址失败: {exc}") from exc
    if stream not in urls:
        raise HTTPException(404, f"没有 {stream} 画面，可用: {list(urls)}")
    with httpx.Client(timeout=30, follow_redirects=True) as c:
        r = c.get(urls[stream])
        if r.status_code >= 400:
            raise HTTPException(502, f"播放清单请求失败: 上游返回 {r.status_code}")
    body = _rewrite_playlist(r.text, urls[stream], "video")
    return PlainTextResponse(body, media_type="application/vnd.apple.mpegurl")


# ---------- 检索 ----------

@app.get("/api/search")
def api_search(q: str = Query(..., min_length=1), limit: int = 60):
    terms = [t for t in re.split(r"\s+", q.strip()) if t]
    if not terms:
        return []
    where = " AND ".join("s.text LIKE ?" for _ in terms)
    params = [f"%{t}%" for t in terms] + [limit]
    with db.connect() as conn:
        rows = conn.execute(f"""
            SELECT s.media_id, s.begin_sec, s.text, l.title, l.start_time, c.name AS course_name
            FROM segment s
            JOIN lecture l ON l.media_id = s.media_id
            JOIN course c ON c.id = l.course_id
            WHERE {where}
            ORDER BY s.media_id, s.begin_sec LIMIT ?
        """, params).fetchall()
    return [dict(r) for r in rows]


# ---------- 观看进度 ----------

class ProgressIn(BaseModel):
    media_id: str
    position_sec: float


@app.post("/api/progress")
def api_progress(p: ProgressIn):
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO progress (media_id, position_sec, updated_at) VALUES (?,?,datetime('now')) "
            "ON CONFLICT(media_id) DO UPDATE SET position_sec=excluded.position_sec, updated_at=datetime('now')",
            (p.media_id, p.position_sec),
        )
    return {"ok": True}


# ---------- 音频与导出 ----------

@app.post("/api/audio/{media_id}")
def api_extract_audio(media_id: str):
    try:
        path = media.extract_audio(media_id)
    except subprocess.CalledProcessError as exc:
        raise HTTPException(500, f"音频提取失败: {exc}") from exc
    return {"path": str(path), "bytes": path.stat().st_size}


@app.get("/api/audio/{media_id}")
def api_get_audio(media_id: str):
    path = cache.AUDIO_DIR / f"{media_id}.m4a"
    if not path.exists():
        raise HTTPException(404, "音频尚未提取")
    return FileResponse(path, media_type="audio/mp4", filename=f"{media_id}.m4a")


@app.post("/api/duration/{media_id}")
def api_duration(media_id: str):
    seconds = media.probe_duration(media_id)
    with db.connect() as conn:
        conn.execute("UPDATE lecture SET duration = ? WHERE media_id = ?", (seconds, media_id))
    return {"duration": seconds}


@app.get("/api/lectures/{media_id}/export")
def api_export(media_id: str):
    text = export.render_lecture_md(media_id)
    if text is None:
        raise HTTPException(404, "课次不存在")
    return PlainTextResponse(text, media_type="text/markdown; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{media_id}.md"'})


@app.get("/api/courses/{course_id}/export")
def api_export_course(course_id: str):
    text = export.render_course_md(course_id)
    if text is None:
        raise HTTPException(404, "课程不存在")
    return PlainTextResponse(text, media_type="text/markdown; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{course_id}.md"'})


@app.get("/api/gaps")
def api_gaps():
    with db.connect() as conn:
        rows = conn.execute("""
            SELECT l.media_id, l.title, l.transcript_state, l.transcript_chars,
                   c.name AS course_name, c.id AS course_id
            FROM lecture l JOIN course c ON c.id = l.course_id
            WHERE l.transcript_state != 'ok'
            ORDER BY c.name, l.start_time
        """).fetchall()
    return [dict(r) for r in rows]


@app.get("/api/stats")
def api_stats():
    with db.connect() as conn:
        total = conn.execute("SELECT COUNT(*) FROM lecture").fetchone()[0]
        ok = conn.execute("SELECT COUNT(*) FROM lecture WHERE transcript_state='ok'").fetchone()[0]
        segs = conn.execute("SELECT COUNT(*) FROM segment").fetchone()[0]
        chars = conn.execute("SELECT COALESCE(SUM(transcript_chars),0) FROM lecture").fetchone()[0]
    token = None
    try:
        from .auth import load_token
        data = load_token()
        token = {"valid": bool(data), "exp": data["exp"] if data else None}
    except Exception:
        pass
    return {
        "lectures": total, "transcripts_ok": ok, "segments": segs,
        "chars": chars, "token": token,
        "cache": cache.stats(),
    }


# ---------- 缓存管理 ----------

@app.get("/api/cache")
def api_cache():
    return cache.stats()


@app.delete("/api/cache/{kind}")
def api_clear_cache(kind: str):
    if kind not in ("video", "audio"):
        raise HTTPException(400, "未知缓存类型")
    return {"freed": cache.clear(kind)}


app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
