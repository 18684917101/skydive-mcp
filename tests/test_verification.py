import unittest
from dataclasses import replace

from verification import Bubble, ChatView, verify_wechat


class WeChatEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.anchor = Bubble("peer", "上一条")
        self.sent = Bubble("self", "测试2", "clear")
        self.before = ChatView("测试联系人", (self.anchor,), "", True)
        self.after = replace(self.before, bubbles=(self.anchor, self.sent))

    def check(self, before, after, expected="unverified"):
        self.assertEqual(verify_wechat("测试联系人", "测试2", before, after), expected)

    def test_new_outgoing_visible_even_if_peer_replies(self):
        self.check(self.before, self.after, "outgoing_visible")
        reply = Bubble("peer", "好的")
        self.check(
            self.before,
            replace(self.after, bubbles=(*self.after.bubbles, reply)),
            "outgoing_visible",
        )

    def test_same_text_old_bubble_or_draft(self):
        self.check(self.after, self.after)
        self.check(self.before, replace(self.before, draft="测试2"))
        self.check(self.before, replace(self.after, draft="测试2"))
        self.check(self.before, replace(self.after, draft=None))
        self.check(self.before, replace(self.before, bubbles=(self.sent, self.anchor)))

    def test_missing_or_unrelated_view(self):
        self.check(None, self.after)
        self.check(self.before, None)
        for bad in (
            dict(title=None),
            dict(title="测试联系入"),
            dict(direct_at_bottom=False),
            dict(bubbles=()),
        ):
            with self.subTest(bad=bad):
                self.check(replace(self.before, **bad), self.after)
                self.check(self.before, replace(self.after, **bad))

    def test_unclear_anchor_or_outgoing(self):
        for bubbles in (
            (self.sent,),
            (self.anchor, self.anchor, self.sent),
            (self.anchor, self.sent, self.sent),
            (self.anchor, replace(self.sent, side="peer")),
            (self.anchor, replace(self.sent, text="测试2 ")),
        ):
            with self.subTest(bubbles=bubbles):
                self.check(self.before, replace(self.after, bubbles=bubbles))

    def test_sending_failure_and_obscured_indicator(self):
        for status, expected in (
            ("sending", "sending"),
            ("failed", "failed"),
            ("unknown", "unverified"),
        ):
            with self.subTest(status=status):
                bubble = replace(self.sent, indicator=status)
                self.check(
                    self.before,
                    replace(self.after, bubbles=(self.anchor, bubble)),
                    expected,
                )
