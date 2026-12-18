import re
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from . import cache, upstream

FFMPEG = "ffmpeg"
PROTOCOLS = "file,crypto,data,https,tcp,tls"
WORKERS = 6
RETRIES = 4


def _fetch_one(url: str) -> bytes:
    last = None
    for attempt in range(RETRIES):
        try:
            with httpx.Client(timeout=90) as client:
                response = client.get(url)
                response.raise_for_status()
                return response.content
        except Exception as exc:
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"下载失败 {url}: {last}")


def _fetch_all(urls: list[str], dest: Path) -> None:
    def grab(item: tuple[int, str]) -> None:
        index, url = item
        (dest / f"{index:05d}.m4s").write_bytes(_fetch_one(url))

    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(grab, enumerate(urls)))


def extract_audio(media_id: str, stream: str = "PC", bitrate: str = "32k") -> Path:
    """抽出一节课的音频，转成低码率单声道。

    平台的音频是独立轨道 seg-*-v2-a1.m4s，原始约 318 kbps 立体声，
    两小时的课有 296 MB。转成 32 kbps 单声道后约 31 MB，用于复习足够。
    串行下载每节要十几分钟，这里并发拉取分片后交给 ffmpeg 解密合并。
    """
    target = cache.AUDIO_DIR / f"{media_id}.m4a"
    if target.exists() and target.stat().st_size > 10240:
        return target
    target.parent.mkdir(parents=True, exist_ok=True)

    urls = upstream.get_stream_urls(media_id)
    if stream not in urls:
        raise RuntimeError(f"没有 {stream} 画面，可用: {list(urls)}")
    url = urls[stream]
    base = url.rsplit("/", 1)[0]
    raw = httpx.get(url, timeout=60).text

    segments = [line.strip() for line in raw.splitlines() if line.strip() and not line.startswith("#")]
    key_ref = re.search(r'URI="([^"]+)"', raw).group(1)
    iv = re.search(r"IV=(\S+)", raw).group(1)
    key_url = "https://jxxk.szu.edu.cn" + key_ref if key_ref.startswith("/") else key_ref

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        audio_urls = [f"{base}/{s.replace('-v1-a1.m4s', '-v2-a1.m4s')}" for s in segments]
        _fetch_all(audio_urls, work)
        (work / "key.mp4").write_bytes(httpx.get(key_url, timeout=30).content)
        (work / "init-v2-a1.mp4").write_bytes(httpx.get(f"{base}/init-v2-a1.mp4", timeout=30).content)

        lines = [
            "#EXTM3U", "#EXT-X-VERSION:6", "#EXT-X-PLAYLIST-TYPE:VOD", "#EXT-X-TARGETDURATION:8",
            f'#EXT-X-KEY:METHOD=AES-128,URI="key.mp4",IV={iv}',
            '#EXT-X-MAP:URI="init-v2-a1.mp4"',
        ]
        for i in range(len(audio_urls)):
            lines.append("#EXTINF:8.0,")
            lines.append(f"{i:05d}.m4s")
        lines.append("#EXT-X-ENDLIST")
        playlist = work / "audio.m3u8"
        playlist.write_text("\n".join(lines), encoding="utf-8")

        subprocess.run(
            [FFMPEG, "-hide_banner", "-loglevel", "error", "-protocol_whitelist", PROTOCOLS,
             "-i", str(playlist), "-vn", "-c:a", "aac", "-b:a", bitrate, "-ac", "1",
             "-y", str(target)],
            check=True, timeout=3600,
        )
    return target


def probe_duration(media_id: str, stream: str = "PC") -> int:
    urls = upstream.get_stream_urls(media_id)
    if stream not in urls:
        return 0
    cmd = [
        "ffprobe", "-hide_banner", "-loglevel", "error",
        "-show_entries", "format=duration", "-of", "csv=p=0", urls[stream],
    ]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    try:
        return int(float(out.stdout.strip()))
    except (ValueError, TypeError):
        return 0
