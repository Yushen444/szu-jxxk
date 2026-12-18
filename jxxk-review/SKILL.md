---
name: jxxk-review
description: >
  深圳大学督导巡课平台（jxxk.szu.edu.cn）课程录播本地复习台的操作工作流：
  启动本地服务、通过 Tabbit 刷新凭证、同步课程/课次/文字稿、全文检索考点、
  导出 Markdown 与音频、排查视频无法播放。
  Use when 用户提到课程回放、录播、录课、巡课平台、jxxk、文字稿、复习台、
  播放不了视频、刷新凭证、同步文字稿、搜索课程内容、导出课程文字稿。
  Triggers: 课程回放, 录播, 录课, 巡课, jxxk, 深大录播, 文字稿, 复习台, 课程视频打不开, 凭证过期.
---

# 深大录播复习台工作流

把 jxxk.szu.edu.cn 的课程录像接到本地：播放带 HLS 分片缓存，文字稿与播放进度联动，支持全文检索、Markdown 导出和音频提取。

本 skill 目录即程序根目录（复制或软链到 `.claude/skills/jxxk-review/` 即可被 Claude Code 识别）：

```
jxxk-review\
├── app\              FastAPI 服务端与前端
├── data\             运行后生成：jxxk.db（课程/课次/文字稿/观看进度）、token.json（平台凭证）
├── cache\            运行后生成：视频分片与音频缓存，可随时清空
├── scripts\jxxk.py   命令行助手
├── run.py            启动本地服务
└── references\       api.md、troubleshooting.md
```

## Quick Reference

| 需求 | 命令 |
| --- | --- |
| 启动复习台 | `python run.py`，浏览器开 http://127.0.0.1:8787 |
| 查看整体状态 | `python scripts/jxxk.py status` |
| 刷新凭证 | `python scripts/jxxk.py token` |
| 同步课程列表 | `python scripts/jxxk.py sync-courses` |
| 同步某门课课次 | `python scripts/jxxk.py sync-lectures <course_id>` |
| 同步文字稿 | `python scripts/jxxk.py sync-transcripts all` 或 `<course_id>` |
| 检索考点 | `python scripts/jxxk.py search 欧拉公式` |
| 查看文字稿缺口 | `python scripts/jxxk.py gaps` |
| 导出单节课 | `python scripts/jxxk.py export <media_id> --out 文件.md` |
| 导出整门课 | `python scripts/jxxk.py export-course <course_id> --out 课程.md` |
| 提取音频 | `python scripts/jxxk.py audio <media_id>` |
| 查看/清空缓存 | `python scripts/jxxk.py cache`、`cache --clear video` |

所有命令在 skill 根目录执行。服务端和命令行共用 `data/jxxk.db`。

## 凭证

平台 JWT 有效期约 12 小时，存在 `data/token.json`。凭证过期时：

- 本机有 Tabbit CLI 时自动刷新：打开 jxxk 首页，从请求头捕获新的 `token`。
- 没有 Tabbit 时，前端点击顶栏「凭证」会弹出粘贴框：在浏览器登录 jxxk.szu.edu.cn 后，从开发者工具 Network 面板的请求头复制 `token` 粘贴进去即可。

学校统一身份认证需要人工交互，程序不做登录表单，也不保存学号密码。刷新失败时提示「请在 Tabbit 中重新登录 jxxk.szu.edu.cn 后重试」，用户登录后执行 `token` 命令即可。

## 播放与缓存

- 每节课四路画面：电脑画面 PC、教师画面 TP、学生画面 SP、主画面 PRIMARY。默认用 PC，复习以板书/PPT 为主时足够。
- 平台只提供 1080p 单档，没有低码率版本。
- 视频经本地 `/api/playlist` 与 `/proxy/video` 代理播放，分片落盘缓存；缓存键只取 URL 路径，签名参数变化不影响命中。
- 音频是独立轨道 `seg-*-v2-a1.m4s`，`audio` 命令并发下载后转成 32 kbps 单声道 m4a，单节约 31 MB。

## 排障

视频打不开时按 `references/troubleshooting.md` 的顺序排查：服务是否在运行 → 凭证是否过期 → Tabbit 是否已登录 → 代理请求状态码。前端播放器区域会直接显示错误原因和「重试 / 刷新凭证」按钮。

## 铁律

1. **不整门课下载视频**：单节四路合计约 9 GB，441 节约 882 GB。复习用文字稿、音频和按需播放，不要批量下视频。
2. **文字稿是平台 ASR 产出**：同音错字多（「复变函数」可能识别成「普遍函数」），公式无法转写。引用时要注明来自自动识别，需要精确推导时看视频电脑画面。
3. **凭证只写 `data/token.json`**：不写进其他文件、日志或对话输出。
4. **不改 `data/jxxk.db` 里的已有文字稿**：只通过同步命令重拉。
5. **不自动登录**：需要用户在浏览器或 Tabbit 完成登录，程序只复用会话。
