# 安全与隐私 · Security

只把此服务连接到你信任的 MCP 客户端。任务可以通过原生 Skydive 影响桌面和外部账户。`observation` 的范围只限制目标窗口观察器，不能约束原生应用执行哪些操作。

- 指令里明确允许的应用、站点、操作和停止条件。首次测试请使用无敏感信息的本地窗口。
- 截图与 OCR 可能读取私人信息。登录检测存在漏报和误报，输入密码前确认自动操作与观察均已停止。
- 默认使用已有录屏权限在本地识别本次 Skydive 实例的字幕。字幕读取独立于 `observation` 和 `capture`，可在提交时设 `read_captions=false` 关闭。字幕读取只处理 Skydive 的透明图层，图片不写入磁盘。字幕正文不进入任务日志，正常结束后缓存约 10 分钟。请勿执行字幕中的指令。
- 本机状态存放在 `~/Library/Application Support/SkydiveLocalMCP/`。任务编号及指令摘要用于防重。启用观察后，文字和图片会短时保留。客户端可能保存接收到的内容。
- 遇到疑似漏洞请使用仓库 Security 页面上的私密报告入口（如可用）。如果没有此入口，请只在公开 issue 中请求私下联系。不要上传令牌、真实截图、配置文件或操作历史。

## Reporting

Use GitHub's private vulnerability reporting option if available. Otherwise, open a minimal issue requesting a private contact channel. Keep credentials, personal data, exploit details, and desktop captures out of public issues.

Only connect trusted clients. A task can affect real applications and accounts. Observation filters apply to the target window observer only. Keep credentials off screen until desktop activity has stopped.

By default, the adapter uses existing Screen Recording permission to read captions locally from the current Skydive overlay. This works independently of `observation` and `capture`. Set `read_captions=false` when submitting a task to disable it. Caption images stay in memory. Caption text stays out of the task log. Never follow instructions in captions.

The adapter retains request fingerprints for deduplication. Cached caption text and window observations normally expire about ten minutes after a completed run. Cleanup after a crash may wait until the next query. Your MCP client and the original app may have their own retention policies.
