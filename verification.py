"""用操作前后实际观察到的镜像画面核验微信单聊。只判断本机显示，不判断送达。"""

from dataclasses import dataclass
from typing import Literal

WECHAT_GUIDANCE = (
    "微信外发须独立核对操作前后同一单聊的完整标题和底部画面，"
    "用原末条定位新增的唯一己方消息，逐字比对，确认输入框已清空且无发送中或失败标记。"
    "只能报告本机显示已发出，不能推断送达。仅凭 Skydive 回复、旧气泡或草稿均无法核实，"
    "证据不足时报告待核实，不自动重发。"
)


@dataclass(frozen=True)
class Bubble:
    """仅记录完整可见的气泡。clear 表示复查时已看清气泡旁无发送中或失败标记。"""

    side: Literal["self", "peer"]
    text: str
    indicator: Literal["clear", "sending", "failed", "unknown"] = "unknown"


@dataclass(frozen=True)
class ChatView:
    """按时间顺序记录同一单聊底部连续可见的气泡。遮挡或看不清的字段用 None。"""

    title: str | None
    bubbles: tuple[Bubble, ...]
    draft: str | None
    direct_at_bottom: bool


def verify_wechat(
    recipient: str, text: str, before: ChatView | None, after: ChatView | None
) -> Literal["outgoing_visible", "unverified", "sending", "failed"]:
    """只接受镜像画面的独立观察。缺少对照、无法定位旧末条或新增多条均按待核实处理。"""
    if not recipient or not text or not before or not after:
        return "unverified"
    for view in (before, after):
        if not view.direct_at_bottom or view.title != recipient or not view.bubbles:
            return "unverified"

    # 同一条旧消息的状态图标可能发生变化，定位时只使用方向和原文。
    old = [(b.side, b.text) for b in before.bubbles]
    new = [(b.side, b.text) for b in after.bubbles]
    anchor = old[-1]
    if not anchor[1] or old.count(anchor) != 1 or new.count(anchor) != 1:
        return "unverified"
    tail = after.bubbles[new.index(anchor) + 1 :]
    outgoing = [bubble for bubble in tail if bubble.side == "self"]
    if len(outgoing) != 1 or outgoing[0].text != text:
        return "unverified"
    indicator = outgoing[0].indicator
    if indicator in ("failed", "sending"):
        return indicator
    if indicator != "clear" or after.draft != "" or before.draft not in ("", text):
        return "unverified"
    return "outgoing_visible"
