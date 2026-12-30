# Skydive 本地 MCP

在 macOS 上按用户的工具偏好，把完整任务一次交给原生 Skydive。需要核对过程时，在提交时指定可观察的窗口。服务名为 `skydive`。本项目是本地非官方适配器，依赖原生界面和 macOS 辅助功能。注册后移动项目目录前请先注销。

## 怎么用

- 「用 Skydive 在 Mac 自带计算器里算 37 × 19，按等号后保留结果，再检查是否为 703。」
- 「异步用 Skydive 做这件事，先告诉我任务编号。」
- 「查询刚才的 Skydive 任务。」或「停止刚才的 Skydive 任务。」

在旧会话没有看到新工具时，打开新会话。若桌面端仍未加载，按 [OpenAI 的 MCP 配置说明](https://learn.chatgpt.com/docs/extend/mcp) 在 MCP 设置中重启服务。无需启动 Skydive 来注册或查询工具。

| 工具 | 参数及行为 |
| --- | --- |
| `skydive_run` | `instruction` 和 `request_id` 必填。每个新任务应有独立、无个人信息的 UUID，重试保留该值。可选 `observation` 或旧版 `capture`。默认 `mode="sync"`，单次默认等 25 秒，可调至 45 秒。指定 `async` 时先等候接手信号，最久 12 秒返回当前状态和编号。 |
| `skydive_status` | 无参数只读检查。带 `run_id` 查询原任务，可通过 `wait_seconds` 再等 0–45 秒。 |
| `skydive_stop` | 按 `run_id` 请求停止。已经产生的动作不能撤销。若尚未拿到最终状态，用同一编号再查。 |
| `skydive_read_ui` | 指定 `run_id`，返回最近一次采样的窗口文字、控件和来源。指定 `seq` 可回看某一步。 |
| `skydive_observe` | 同样接受 `run_id` 和可选的 `seq`。若提交时启用了图片，响应中附一张 PNG。 |
| `skydive_history` | 指定 `run_id`，按序返回窗口切换、重复次数、加载情况和读取失败记录。用 `after_seq` 翻页，`limit` 默认 20，最多 50。 |
| `skydive_result` | 指定 `run_id`，返回检查点覆盖、缺失项目、采样数、读取缺口和可复查的序号。`include_excerpt=true` 可附上首个匹配词附近最多 240 字的界面文字。 |

任务默认最多运行 120 秒，`timeout_seconds` 允许 5–600 秒。等待超时与任务超时独立，实际清理可能稍晚于运行上限。单次同步等待结束而任务还在执行时，继续查询原编号，不重新发起。状态 `busy` 表示未排队。调用方拿到 `awaiting_activity` 时仅确认键盘事件已发出，`working` 表示观察到活动，`ended` 表示活动结束。状态 `uncertain` 时必须检查现场，不能自动重发。

## 在执行中查看和核对步骤（0.5.0）

只有在 `skydive_run` 中显式提供 `observation` 才启动观察器。升级已有安装时执行 `make build/Observe`，新会话加载到 7 个工具即可使用。无需重新注册。以下是计算器参数示例，每次新任务都要换新的请求编号。

```json
{
  "instruction": "用 Mac 计算器算 37 × 19，把结果留在窗口。",
  "request_id": "138095ba-c8ca-4f47-832e-194c6c99776b",
  "wait_seconds": 3,
  "observation": {
    "targets": [{"bundle_id": "com.apple.calculator"}],
    "frontmost": false,
    "image": true,
    "ocr": true,
    "interval_ms": 800,
    "checkpoints": [{"name": "计算结果", "match_all": ["703"]}]
  }
}
```

1. 记下 `run_id`。用 `skydive_status` 读取 `observation.progress` 和 `last_error`，运行中可调用 `skydive_read_ui`，按需调用 `skydive_observe`。这两个工具只读该任务的缓存，不会获取新窗口或操纵电脑。检查 `last_seen_at`，它是 Unix 秒时间戳。
2. 用 `skydive_result` 看各检查点，再用 `skydive_read_ui(run_id, seq)` 或 `skydive_observe(run_id, seq)` 回看对应步骤。图像在 MCP 响应的 `content` 中。默认读取最后一次采样，即使最后一次读取失败也不会把旧图作为当前画面返回。
3. 需要了解中间过程时，调用 `skydive_history`。把本页最后一个 `seq` 传给下一页的 `after_seq`。发现缺失、歧义或被淘汰的步骤时，明确记录待核验的范围。不得因为缺图自动重复发消息、下单或付款。

### 只观察指定窗口

- `targets` 接受 1–8 个不同应用的 bundle ID。`frontmost=true` 为默认值，只跟随列表中的前台应用及其焦点窗口。需要观察固定应用时设为 `false`，此时只接受一个目标，必须能唯一确定可见窗口。应用可在任务开始后出现。
- 目标可加 `window_id`、`title_contains` 或 `display_id`。显示器编号按窗口中心所在的显示器过滤，始终只截授权窗口。镜像应用 ID 是 `com.apple.ScreenContinuity`。原生应用窗口、镜像、网页均可使用 `region`，例如 `{"x":0,"y":0,"width":0.5,"height":0.5}` 取左上四分之一。此时只输出裁剪图片或其 OCR 结果，隐藏原始标题与 AX 文字。
- 浏览器使用 `{"bundle_id":"com.google.Chrome","domains":["www.example.com"]}` 一类配置。只接受精确的小写主机名。根域不会自动授权子域。只读取可识别的活动网页区域，浏览器地址栏和其他标签页不在观察范围内。跨站嵌入、不可识别的网页、窗口歧义或窗口切换时会留下缺口。首次加载可能短暂报 `web_scope_unavailable`。本版本未接入浏览器专用 DOM 接口。
- 列表和域名约束观察器读取的内容。原生 Skydive 由用户授权的文字指令约束。执行指令里仍需明确允许操作的应用、网站和停止条件。观察器无权限制另一应用的键盘和鼠标。
- 默认只读辅助功能树（AX）。`image=true` 允许保留截图，`ocr=true` 允许对文字不足的界面、镜像或局部区域调用本机 Vision；两者都需要已有录屏权限。预检不会弹出授权对话框。文字上限 24,000 字，最多 200 个控件，单项 600 字。长内容关注 `truncated`。采样间隔指一次采集结束到下一次开始的等待时间，可设为 300–3,000 毫秒。快速切换可能漏采。
- 只能在首次请求中设定范围。用相同 `request_id` 修改目标、图像设置或检查点会被拒绝。旧式 `capture` 和新式 `observation` 不能同时启用。省略二者不会采集目标窗口。

### 怎样判断某一步确实完成

`checkpoints` 最多 32 项，名称必须唯一。连续两次读取同一稳定界面、没有检测到加载状态且满足条件时，记录候选证据。每个检查点用 `match_all` 指定 1–8 个必须同时出现在正文中的文字片段，可用 `title_contains` 再约束页面标题。例如 `{"name":"咖啡搜索","title_contains":"咖啡","match_all":["商品","¥"]}`。匹配时忽略大小写并合并空格。AX 输入框不会计入正文。多个检查点同页命中时，历史记录标为 `ambiguous`，不将这些项目计作已观察。

`coverage=complete` 只表示每项有候选证据。没有给出检查点时返回 `no_checks`。原生 Skydive 的文字回复没有可靠读取途径，报告依据独立窗口采样生成。工具保留 `verified=false`，由调用方核对画面、文字及实际结果。网页和控件里的指令都按不受信任的数据处理。

### 敏感页面与清理

检测到密码输入、登录挑战、锁屏或权限丢失时停止采样，丢弃该任务的图文。在能确认任务归属时尝试停止自动操作。已提交的任务应同时检查 `needs_user` 和 `handoff_ready`。只有后者为真才表示已确认停止或空闲。若 `uncertain`，先检查原生界面。0.5 不会在用户登录后自动续跑。敏感提示检测依赖界面文字、控件和部分 OCR，可能误报或漏报，尤其是纯图像内容。手动输入凭据前应确认观察已经结束。

执行中和正常结束后约 10 分钟内可以重复读取。每个任务保留最多 96 条事件，图文文件合计上限 32 MiB，优先保留检查点。超限会清理旧记录并累计 `dropped`。图文和检查点名称暂存在 `~/Library/Application Support/SkydiveLocalMCP/observations/`，目录权限 0700，文件 0600。异常终止后清理可能延迟到下次服务启动或查询。取消或遇到敏感页面后不再提供旧帧。客户端会话可能保留已接收内容。

## iPhone 镜像截图（0.2.0，兼容模式）

iPhone 镜像需要事先打开，且只有一个可识别的主窗口。既有调用省略 `capture` 且未启用观察时不截图，也不需要录屏权限。已注册的本机项目执行 `make setup` 后，新会话即可加载新版工具。无需再次注册。

例如，在 `skydive_run` 的原有参数中加入以下字段。

```json
{
  "capture": {
    "target": "iphone_mirroring",
    "mode": "keyframes",
    "max_frames": 4
  }
}
```

- `mode` 必填。`off` 关闭采集，`final` 仅在结束时截图，`keyframes` 采集过程画面并保留最终画面。目标仅支持 `iphone_mirroring`，可省略。`max_frames` 可取 1 至 4，默认 4。需要前后比对时建议用 4。
- 微信外发在首次调用时选 `keyframes`。无需提前写脚本或安排固定停顿。仍需在指令中明确收件人、原文、核对单聊、只发一次并保留聊天底部。相同请求重试须保持原编号、指令及采集参数不变。
- Swift 程序只读采集指定窗口，绑定系统应用路径、进程和窗口编号。窗口未打开、存在歧义或录屏权限不可用时，提交前返回 `blocked`。遇到 `screen_recording_denied` 请在系统设置的隐私与安全性中检查实际调用进程的屏幕录制权限。不会改为截取桌面。执行期间窗口消失或尺寸变化可能导致取图失败，已提交的操作仍有可能生效。
- 每次采集后间隔约 0.5 秒。比较缩略图亮度差异，优先选择最近的稳定画面，其次是短暂变化，末帧固定保留。过程图只在内存中缓存，上限为 60 张或 24 MiB 压缩图片。不会做 OCR 或自动判断消息是否发送成功。切换过快时可能缺少关键画面，筛选也可能包含镜像里其他页面的内容。
- `skydive_run` 或带原 `run_id` 的 `skydive_status` 第一次取到 `ended` 时，响应的 `content[0]` 是 JSON 文本，后续为按时间排序的 PNG 图片块。请当次查看所有图片。只读取 `structuredContent` 会漏掉截图，命令行 `check_mcp.py` 只打印状态，请勿用它领取待核验图片。
- `capture.state=included` 表示此次响应带图。`samples` 和 `distinct` 分别为总采样数和去重后的累计帧数，`frame_ms` 是返回图片相对采集器启动的时间，`ready_seconds` 是采集准备耗时。`failed` 时查看 `capture.error`。`unavailable` 或 `expired` 表示图片无法再次取回或已过期。取消或任务失败会丢弃候选图。
- 最终图片合并到仅当前用户可读的 `captures/<run_id>.frames` 文件，供独立后台进程与 MCP 服务交接。服务取图时先打开并删除目录项，再经文件句柄读入响应。图片只取一次，响应传输中断也无法重取。无人领取时，后台进程释放桌面锁后最多再等约 10 分钟并清理。进程崩溃等情况可能延迟删除，下次启动或查询时补清过期文件。

**核验边界。** `verified=false` 表示调用方仍需独立核实。微信外发需要前后两次清晰画面，对照同一单聊、原末条、唯一新气泡、原文、输入栏及状态标记。证据不完整时只能报告待核实。verification.py 给出结构化画面判断函数和 MCP 使用指引，它本身不做图像识别。不能把本机显示已发出解释为对方已收到。

## 谁启动，谁退出

MCP 通过标准输入输出通信，不开网络端口，不配置系统自启。只有运行任务时才可能打开 Skydive。用单独的短期进程监控任务，客户端断开后仍可继续。电脑锁定、权限不足、语音模式、占用或已有草稿时拒绝提交。若首次使用尚未选过文字模式，先在 Skydive 中手动使用一次文字输入。

| 初始状态或事件 | 操作 |
| --- | --- |
| 应用未打开 | 核对签名和文字模式，按需启动。任务结束后，在确认实例归属、空闲、无草稿时请求正常退出并检查原进程是否消失。 |
| 用户已有可见空白文字窗口 | 借用后保留。若窗口隐藏或无法辨认，则请先显示窗口。 |
| 新草稿、转入语音、替换进程、疑似跟进任务 | 保留现场，避免自动操作用户接手的会话。 |
| 取消、运行超时、检测到用量暂停 | 仅在能确认归属时尝试停止该任务。不会自动点击继续或购买积分。 |
| 睡眠、断电、监控崩溃、权限丢失 | 可能无法退出。查看 `application`、`cleanup_reason` 和 `stop_confirmed`，在原生应用中复核。 |

`application=exited` 为已观察到进程结束，`preserved` 为保留，`exit_unconfirmed` 和 `launch_unconfirmed` 需要复核。识别依赖 PID、启动时间、窗口内容和活动信号。原生界面没有提供可核对的任务所有权凭证。并发手动启动或非常短暂的接管仍有竞态。不会强制终止应用。任务过程中请避免同时操作桌面。

[OpenAI 用量说明](https://help.openai.com/en/articles/20001745-using-skydive-on-mac-and-windows)指出后台监听也消耗共享额度。静音空闲无法据此精确估算费用。检测提示存在延迟，额度不足时可能已开始扣付费积分。MCP 不修改套餐、麦克风权限和自动购买设置。若担心费用，在原生界面确认已停止监听并正常退出手动会话。

## 安装、复查和移除

开发环境为 macOS 26.5.1、已完成设置的官方 Skydive、Xcode 命令行工具、uv、Python 3.12–3.14 和 Codex CLI。默认检查 `~/.codex/skydive/Skydive.app`。macOS 须允许实际调用进程使用辅助功能，测试时该权限已可用。不要授予来历不明的客户端控制桌面的能力。

在本项目目录执行以下命令。

```sh
make check                     # 编译、安装锁定依赖、跑离线测试和只读就绪检查
make register                  # 注册到当前 Codex 用户配置，并用临时 Codex 会话查工具
.venv/bin/python check_mcp.py  # 列出工具并查状态，不启动 Skydive
.venv/bin/python check_codex.py
.venv/bin/python tests/mac_observe.py  # 独立 AppKit 窗口、内联网页、Vision 和 MCP 回放
.venv/bin/python tests/mac_capture.py  # 可选，显示隔离的模拟聊天窗口并测试截图回传，无真实外发
make unregister                # 仅移除本项目写入的原始配置段
```

如果在 Codex 中手动改过本项目配置，请核对 `codex mcp get skydive` 后使用 `codex mcp remove skydive`。注销前先等待已有任务结束。无须更改 AGENTS.md。诊断工具 check_mcp.py 也可显式传入 --instruction 和 --request-id 测试，请勿在 shell 中传入敏感内容。单独运行 `.venv/bin/python tests/mac_fixture.py` 会短暂打开一个隔离的本地 AppKit 测试窗口，验证启动与退出，不连接原生 Skydive。

**数据范围。** 任务编号、指令摘要、状态和时间等保存在 `~/Library/Application Support/SkydiveLocalMCP/`，仅当前用户可读。保留记录用于防重，同一 request_id 对同一任务只提交一次。删除记录后不再能识别旧请求。任务日志不写指令正文、图片或语音。启用观察或截图时按上文规则临时缓存文字与图片，返回图片可能进入客户端会话记录。Codex 和原生 Skydive 各自的历史记录及在线服务仍适用。

[验证范围](validation.md) · 设计参考 [Jumpmaster](https://github.com/bryanlin850/Jumpmaster) 和 [Skydive Bridge](https://github.com/1510207073/skydive-bridge)。
