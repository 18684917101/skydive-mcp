# 安全与隐私 · Security

只把此服务连接到你信任的 MCP 客户端。任务可以通过原生 Skydive 影响桌面和外部账户。观察范围只限制本项目读取的界面，不能约束原生应用执行哪些操作。

- 指令里明确允许的应用、站点、操作和停止条件。首次测试请使用无敏感信息的本地窗口。
- 截图与 OCR 可能读取私人信息。登录检测存在漏报和误报，输入密码前确认自动操作与观察均已停止。
- 本机状态存放在 `~/Library/Application Support/SkydiveLocalMCP/`。任务编号及指令摘要用于防重。启用观察后，文字和图片会短时保留。客户端可能保存接收到的内容。
- 遇到疑似漏洞请使用仓库 Security 页面上的私密报告入口（如可用）。如果没有此入口，请只在公开 issue 中请求私下联系。不要上传令牌、真实截图、配置文件或操作历史。

## Reporting

Use GitHub's private vulnerability reporting option if available. Otherwise, open a minimal issue requesting a private contact channel. Keep credentials, personal data, exploit details, and desktop captures out of public issues.

Only connect trusted clients. A task can affect real applications and accounts. Observation filters apply to the local observer only. Keep credentials off screen until desktop activity has stopped. The adapter retains request fingerprints for deduplication. Temporary observations normally expire about ten minutes after a completed run. Cleanup after a crash may wait until the next query. Your MCP client and the original app may have their own retention policies.
