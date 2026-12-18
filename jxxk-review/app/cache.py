import hashlib
import shutil
import time
from pathlib import Path

CACHE_ROOT = Path(__file__).resolve().parent.parent / "cache"
VIDEO_DIR = CACHE_ROOT / "video"
AUDIO_DIR = CACHE_ROOT / "audio"
DEFAULT_VIDEO_LIMIT = 20 * 1024**3


def key_for(url: str) -> str:
    """按去掉签名参数后的路径计算缓存键，同一分片换签名后仍命中本地缓存。"""
    path = url.split("?", 1)[0]
    return hashlib.sha1(path.encode("utf-8")).hexdigest()


def path_for(kind: str, url: str) -> Path:
    root = VIDEO_DIR if kind == "video" else AUDIO_DIR
    digest = key_for(url)
    return root / digest[:2] / digest


def read(kind: str, url: str) -> bytes | None:
    p = path_for(kind, url)
    return p.read_bytes() if p.exists() else None


def write(kind: str, url: str, data: bytes) -> Path:
    p = path_for(kind, url)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(p)
    return p


def usage(kind: str) -> int:
    root = VIDEO_DIR if kind == "video" else AUDIO_DIR
    if not root.exists():
        return 0
    return sum(f.stat().st_size for f in root.rglob("*") if f.is_file())


def enforce_limit(limit: int = DEFAULT_VIDEO_LIMIT) -> int:
    files = [f for f in VIDEO_DIR.rglob("*") if f.is_file() and f.suffix != ".part"]
    total = sum(f.stat().st_size for f in files)
    if total <= limit:
        return 0
    removed = 0
    for f in sorted(files, key=lambda x: x.stat().st_atime):
        if total <= limit:
            break
        size = f.stat().st_size
        f.unlink()
        total -= size
        removed += size
    return removed


def clear(kind: str) -> int:
    root = VIDEO_DIR if kind == "video" else AUDIO_DIR
    if not root.exists():
        return 0
    size = usage(kind)
    shutil.rmtree(root)
    root.mkdir(parents=True, exist_ok=True)
    return size


def stats() -> dict:
    return {
        "video_bytes": usage("video"),
        "audio_bytes": usage("audio"),
        "video_files": sum(1 for _ in VIDEO_DIR.rglob("*") if _.is_file()) if VIDEO_DIR.exists() else 0,
        "audio_files": sum(1 for _ in AUDIO_DIR.rglob("*.m4a")) if AUDIO_DIR.exists() else 0,
    }
