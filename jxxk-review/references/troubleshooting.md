# 视频打不开排查顺序

1. **服务是否在运行**
   ```powershell
   curl.exe -sS -o NUL -w "%{http_code}" --max-time 5 http://127.0.0.1:8787/
   ```
   返回 000 说明服务没启动，在 skill 根目录执行 `python run.py`。

2. **凭证是否过期**
   ```powershell
   python scripts/jxxk.py status
   ```
   看 `token.valid` 与 `token.remaining`。为 false 或剩余不足 2 分钟时执行：
   ```powershell
   python scripts/jxxk.py token
   ```
   成功会输出新的剩余时间。失败时：装了 Tabbit 的机器让用户在 Tabbit 重新登录 jxxk.szu.edu.cn 后再执行；没有 Tabbit 的机器在网页顶栏点「凭证」弹窗手动粘贴 token。

3. **登录状态**
   浏览器打开 https://jxxk.szu.edu.cn/index.html#/，若跳转到学校统一身份认证页，需要用户手动登录。程序不做登录表单。

4. **接口逐层检查**
   - `GET /api/token`：确认凭证状态。
   - `GET /api/lectures/<media_id>/streams`：应返回 PC/TP/SP/PRIMARY 的 m3u8 地址；401 是凭证问题，502 是上游问题。
   - `GET /api/playlist/<media_id>?stream=PC`：应返回以 `#EXTM3U` 开头的清单，分片地址指向 `/proxy/video?u=...`。
   - `GET /proxy/key?u=...`：应返回 16 字节。
   - `GET /proxy/video?u=...`：第一次 `X-Cache: MISS`，第二次 `X-Cache: HIT`。返回 502 且提示签名过期时，重新打开课次页面即可重新取签名地址。

5. **前端表现**
   - 播放器区域出现错误浮层：按浮层文字处理，按钮「重试」重新打开当前课次，「刷新凭证」调用 `POST /api/token` 后自动重试。
   - 一直黑屏无浮层：打开浏览器控制台看 `/api/playlist` 与 `/proxy/video` 的响应；确认 hls.js CDN 可访问（`cdn.jsdelivr.net`）。

## 已知非故障情况

- 课次显示「无文字稿」：平台语音识别未产出，不是本地问题；计算机网络整门课 18 节都没有。
- 文字稿有同音错字：平台 ASR 质量，引用时注意核对。
- 切换画面后短暂黑屏：hls.js 重新加载清单与首片，等几秒。
- 单节首次播放较慢：分片边下边缓存，第二遍本地命中。
