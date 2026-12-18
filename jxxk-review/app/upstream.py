import httpx

from .auth import AuthError, get_token, refresh_token

BASE = "https://jxxk.szu.edu.cn"


def _client() -> httpx.Client:
    return httpx.Client(
        base_url=BASE,
        headers={"x-requested-with": "XMLHttpRequest", "accept": "application/json, text/plain, */*"},
        timeout=60,
        follow_redirects=True,
    )


def api_get(path: str, params: dict | None = None, retry: bool = True) -> dict:
    with _client() as c:
        r = c.get(path, params=params, headers={"token": get_token()})
        r.raise_for_status()
        data = r.json()
        if isinstance(data, dict) and data.get("code") in (-10000, "-10000"):
            if retry:
                refresh_token()
                return api_get(path, params, retry=False)
            raise AuthError(
                "凭证已失效，自动刷新后仍被平台拒绝。请在 Tabbit 中重新登录 jxxk.szu.edu.cn 后重试。"
            )
        return data


def fetch_text(path: str, retry: bool = True) -> str:
    with _client() as c:
        r = c.get(path, headers={"token": get_token()})
        r.raise_for_status()
        text = r.text
        if text.startswith('{"success":false'):
            if retry:
                refresh_token()
                return fetch_text(path, retry=False)
            raise AuthError(
                "凭证已失效，自动刷新后仍被平台拒绝。请在 Tabbit 中重新登录 jxxk.szu.edu.cn 后重试。"
            )
        return text


def fetch_text_url(url: str) -> str:
    """抓取已签名的 m3u8 清单原文，签名地址直接访问即可。"""
    with httpx.Client(timeout=60, follow_redirects=True) as c:
        r = c.get(url)
        r.raise_for_status()
        return r.text


def stream_chunk(url: str, headers: dict | None = None) -> httpx.Response:
    with _client() as c:
        return c.get(url, headers=headers or {})


def list_courses() -> list[dict]:
    data = api_get(
        "/university-live/protect/course/page",
        {
            "yearSemesterId": "", "categorySectionId": "", "courseTypeId": "",
            "eduLevelId": "", "path": "", "searchKey": "", "order": 7,
            "courseStatus": "", "pageIndex": 1, "pageSize": 100,
            "ifOrdinaryEquipment": "false",
        },
    )
    return [
        {
            "id": c["id"],
            "name": c["name"],
            "semester": c.get("yearSemesterName"),
            "teacher": c.get("teacher"),
            "section": c.get("categorySectionName"),
            "resource_count": c.get("courseResourceCount") or 0,
        }
        for c in data["data"]["content"]
    ]


def list_lectures(course_id: str) -> list[dict]:
    data = api_get(
        "/university-live/protect/courseResource/page",
        {
            "courseId": course_id, "searchKey": "", "liveState": "", "aiLabel": "",
            "liveStartTimeGe": "", "liveStartTimeLe": "", "videoCreateTimeGe": "",
            "videoCreateTimeLe": "", "pageCount": 0, "pageIndex": 1, "pageSize": 300,
            "total": 0, "status": "", "order": "",
        },
    )
    out = []
    for item in data["data"]["content"]:
        live = item.get("liveDTO") or {}
        media_ids = live.get("mediaVideoIds") or []
        out.append(
            {
                "media_id": media_ids[0] if media_ids else None,
                "title": live.get("title") or item.get("targetName"),
                "start_time": live.get("startTime"),
                "duration": live.get("lessonTimeCount"),
            }
        )
    return out


def get_stream_urls(media_id: str) -> dict[str, str]:
    data = api_get("/university-live/protect/video/getVideoPlayUrl", {"mediaVideoId": media_id})
    urls = {}
    for group in data["data"]["content"]:
        for stream in group.get("streams") or []:
            urls[group["streamType"]] = stream["playUrl"]
    return urls


def get_transcript_page(media_id: str, page_index: int, page_size: int = 100) -> dict:
    data = api_get(
        "/university-live/public/aiServer/pageForStreamVoice",
        {"mediaVideoId": media_id, "pageIndex": page_index, "pageSize": page_size},
    )
    return data["data"]


def get_all_transcript(media_id: str) -> list[dict]:
    first = get_transcript_page(media_id, 1)
    items = list(first["content"])
    total_pages = first["pageCount"]
    for page in range(2, total_pages + 1):
        items.extend(get_transcript_page(media_id, page)["content"])
    return items


def get_lecture_detail(video_id: str) -> dict:
    return api_get("/university-live/protect/video/item", {"id": video_id})["data"]
