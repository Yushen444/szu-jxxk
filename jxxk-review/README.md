# 深大录播复习台

把深圳大学督导巡课平台（jxxk.szu.edu.cn）的课程录像接到本地，带文字稿、检索和缓存。

本目录既是可独立运行的程序，也是 Claude Code 的 skill（`SKILL.md`）。把整个目录复制到 `.claude/skills/jxxk-review/` 即可被 Claude Code 识别。

## 启动

```
python run.py
```

浏览器打开 http://127.0.0.1:8787

首次使用：顶部点「同步课程」，选课程后点「同步课次」，进入课次后如无文字稿点「同步文字稿」。也可以直接运行 `python sync_all.py 2026-2027-1` 批量同步整个学期。

## 命令行助手

```
python scripts/jxxk.py status
python scripts/jxxk.py token
python scripts/jxxk.py search 欧拉公式
python scripts/jxxk.py export <media_id> --out 课次.md
```

全部子命令见 `SKILL.md`。

## 依赖

- Python 3.10+，安装 `pip install -r requirements.txt`（`fastapi` `uvicorn` `httpx`）
- 系统命令：`ffmpeg` `ffprobe` 在 PATH 中（仅导出音频时需要）
- 凭证：在浏览器登录 jxxk.szu.edu.cn。装了 Tabbit 时自动刷新凭证；没有 Tabbit 时点顶栏「凭证」手动粘贴 token

## 批量同步文字稿

```
python sync_all.py 2026-2027-1
```

## 凭证

缓存在 `data/token.json`。凭证失效时：检测到 Tabbit CLI 就自动重新抓取；没有 Tabbit 时在顶栏「凭证」弹窗手动粘贴 token（从浏览器开发者工具里该站点的请求头复制）。前端顶栏显示剩余时间并提供刷新按钮。

## 目录

- `app/` 服务端与前端
- `data/` 运行后生成：SQLite 数据库与凭证
- `cache/` 运行后生成：视频分片与音频缓存，可以随时清空
- `scripts/jxxk.py` 命令行助手
- `references/` 接口与排障备忘

## 已知限制

- 平台只提供 1080p 单档视频，没有低码率版本
- 字幕是平台自己的语音识别，同音错字较多，公式无法转写
- 计算机网络整门课没有文字稿，需要用音频跑本地语音识别补
