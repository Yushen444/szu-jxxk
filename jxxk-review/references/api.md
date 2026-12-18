# jxxk 平台接口备忘

## 认证

- 所有 `/university-*`、`/media-service/*`（除 decryptKey）、`/component-service/*` 请求带请求头 `token: <JWT>`。
- JWT payload 含 `exp`（绝对时间戳），`sub` 为学号。有效期约 12 小时。
- 每次打开页面平台会重新签发 token；有 Tabbit CLI 时程序自动打开首页并监听请求头获取，否则在界面手动粘贴 token。
- 凭证失效时接口返回 `{"success":false,"code":-10000,"message":"当前用户登录凭证失效..."}` 或 `"当前登录会话已过期"`。

## 课程与课次

| 接口 | 说明 |
| --- | --- |
| `GET /university-live/protect/course/page?pageIndex=1&pageSize=100&order=7&ifOrdinaryEquipment=false&...` | 课程列表，`content[].id` 为课程 ID |
| `GET /university-live/protect/courseResource/page?courseId=<id>&pageIndex=1&pageSize=300&...` | 课次列表，`liveDTO.mediaVideoIds[0]` 为媒体 ID |
| `GET /university-live/protect/video/item?id=<videoId>` | 录像元信息，`duration` 为秒，`streams[]` 含各路轨道 |
| `GET /university-live/protect/video/getVideoPlayUrl?mediaVideoId=<mediaId>` | 播放地址，返回 PC/TP/SP/PRIMARY 四组 HLS m3u8 签名地址 |

## 文字稿

- `GET /university-live/public/aiServer/pageForStreamVoice?mediaVideoId=<id>&pageIndex=N&pageSize=100`
- `pageSize` 上限 100，按 `pageCount` 翻页。每条含 `beginSec`、`endSec`、`content`、`speakerText`（教师/学生）。
- 合并规则：同说话人、间隔 ≤3 秒、合并后 ≤260 字，见 `app/sync.py:merge_chunks`。
- `hasSubtitles` 字段全为 false，不可用；判断是否有文字稿看语音接口 `recordCount`。
- vtt 接口 `/university-live/protect/aiServer/video/<id>.vtt?token=<token>` 不稳定，有些课返回 8 字节空文件而语音接口有数据，统一走语音接口。

## 视频流结构

- 每路 m3u8 为单档 1080p，无 `EXT-X-STREAM-INF`。
- 分片：视频 `seg-N-v1-a1.m4s`，音频 `seg-N-v2-a1.m4s`，初始化段 `init-v1-a1.mp4` / `init-v2-a1.mp4`。
- 加密：`EXT-X-KEY:METHOD=AES-128`，密钥 URI 指向 `/media-service/public/video/decryptKey?id=<mediaId>&t=...&sign=...`，该接口无需 token，返回 16 字节。
- 签名：`t=` 是签发时间戳，约 24 小时有效；过期返回 4xx。程序每次请求 `getVideoPlayUrl` 取新地址。
- 分片大小：视频约 2.4 MB/8 秒，音频约 300 KB/8 秒。

## 音频提取

- 直接对视频清单做 `-vn` 仍会下载全部视频分片。必须替换分片后缀 `-v1-a1.m4s` → `-v2-a1.m4s`。
- 本地 m3u8 引用 https 密钥会被 ffmpeg 拒绝（协议白名单），需把密钥下载为本地文件，扩展名用 `.mp4`（`.bin` 被拒绝），并加 `-protocol_whitelist file,crypto,data,https,tcp,tls`。
- 并发 6 路下载分片、每片 4 次重试；12 路会触发 SSL 连接重置。
- 转码 32 kbps 单声道 aac，2 小时课约 31 MB，耗时约 2.5 分钟。
