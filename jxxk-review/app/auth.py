import base64
import json
import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path

TASK_NAME = "jxxk-local"
TOKEN_FILE = Path(__file__).resolve().parent.parent / "data" / "token.json"

_refresh_lock = threading.Lock()


def _tabbit_cli() -> Path | None:
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        return None
    candidate = Path(local) / "Tabbit" / "LocalAgent" / "bin" / "tabbit-cli.exe"
    return candidate if candidate.exists() else None

CAPTURE_JS = """
const p = await context.newPage();
try {
  const tokenPromise = new Promise(resolve => {
    const onReq = r => {
      const t = r.headers()["token"];
      if (t) { p.off("request", onReq); resolve(t); }
    };
    p.on("request", onReq);
    setTimeout(() => resolve(null), 60000);
  });
  await p.goto("https://jxxk.szu.edu.cn/index.html#/", {waitUntil: "domcontentloaded", timeout: 60000});
  const token = await tokenPromise;
  if (!token) throw new Error("未捕获到 token 请求头");
  return {token};
} finally {
  await p.close();
}
"""


class AuthError(RuntimeError):
    """凭证失效且自动刷新失败。"""


def _decode_exp(token: str) -> int:
    payload = token.split(".")[1]
    payload += "=" * (-len(payload) % 4)
    return json.loads(base64.urlsafe_b64decode(payload))["exp"]


def refresh_token() -> str:
    with _refresh_lock:
        return _refresh_token_locked()


def _refresh_token_locked() -> str:
    cli = _tabbit_cli()
    if cli is None:
        raise AuthError(
            "未检测到 Tabbit CLI，无法自动刷新凭证。请在浏览器登录 jxxk.szu.edu.cn，"
            "打开开发者工具从请求头复制 token，然后在复习台顶栏「凭证」里手动填写。"
        )
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as fh:
        fh.write(CAPTURE_JS)
        script = fh.name
    try:
        with open(script, "rb") as stdin:
            proc = subprocess.run(
                [str(cli), "nodejs", "--task", TASK_NAME,
                 "--request-id", f"token-{int(time.time())}", "--timeout-ms", "90000"],
                stdin=stdin, capture_output=True, text=True, timeout=180,
            )
    except Exception as exc:
        raise AuthError(
            "凭证已失效，自动刷新失败。请在 Tabbit 中重新登录 jxxk.szu.edu.cn 后重试，"
            "或在顶栏「凭证」里手动填写 token。"
        ) from exc
    finally:
        os.unlink(script)
    out = proc.stdout.strip()
    start = out.find("{")
    if start < 0:
        raise AuthError(
            "凭证已失效，自动刷新失败。请在 Tabbit 中重新登录 jxxk.szu.edu.cn 后重试，"
            "或在顶栏「凭证」里手动填写 token。"
        )
    try:
        reply = json.loads(out[start:])
    except json.JSONDecodeError as exc:
        raise AuthError(
            "凭证已失效，自动刷新失败。请在 Tabbit 中重新登录 jxxk.szu.edu.cn 后重试，"
            "或在顶栏「凭证」里手动填写 token。"
        ) from exc
    if reply.get("status") != "succeeded":
        detail = reply.get("result", {}).get("error") if isinstance(reply.get("result"), dict) else None
        hint = f"（{detail}）" if detail else ""
        raise AuthError(
            f"凭证已失效，自动刷新失败{hint}。请在 Tabbit 中重新登录 jxxk.szu.edu.cn 后重试，"
            "或在顶栏「凭证」里手动填写 token。"
        )
    try:
        token = reply["result"]["value"]["token"]
    except (KeyError, TypeError) as exc:
        raise AuthError(
            "凭证已失效，自动刷新失败。请在 Tabbit 中重新登录 jxxk.szu.edu.cn 后重试，"
            "或在顶栏「凭证」里手动填写 token。"
        ) from exc
    save_token(token)
    return token


def save_token(token: str) -> None:
    token = token.strip()
    try:
        exp = _decode_exp(token)
    except Exception as exc:
        raise AuthError("token 格式不正确，应为三段式 JWT 字符串") from exc
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_text(
        json.dumps({"token": token, "exp": exp, "saved_at": int(time.time())}),
        encoding="utf-8",
    )


def set_manual_token(token: str) -> dict:
    """保存用户手动粘贴的 token，并返回解析后的状态。"""
    save_token(token)
    status = token_status()
    if not status["valid"]:
        raise AuthError("这个 token 已经过期，请从浏览器重新复制")
    return status


def load_token() -> dict | None:
    if not TOKEN_FILE.exists():
        return None
    try:
        data = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    return data if data.get("exp", 0) > time.time() + 120 else None


def token_status() -> dict:
    data = None
    if TOKEN_FILE.exists():
        try:
            data = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            data = None
    if not data:
        return {"valid": False, "exp": None, "remaining": 0}
    remaining = int(data.get("exp", 0) - time.time())
    return {"valid": remaining > 120, "exp": data.get("exp"), "remaining": max(remaining, 0)}


def get_token() -> str:
    data = load_token()
    if data:
        return data["token"]
    return refresh_token()
