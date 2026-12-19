import unittest

import helpers  # noqa: F401

import ai
import language


class ParseJsonTest(unittest.TestCase):
    def test_variants(self):
        self.assertEqual(ai.parse_json('{"a":1}'), {"a": 1})
        self.assertEqual(ai.parse_json('```json\n{"a":1}\n```'), {"a": 1})
        self.assertEqual(ai.parse_json('好的：{"a":1} 以上'), {"a": 1})
        with self.assertRaises(ValueError):
            ai.parse_json("没有 JSON")


class ClientTest(unittest.TestCase):
    def make(self, replies):
        c = ai.Client(env={"LLM_MODEL": "m1", "LLM_FALLBACK_MODELS": "m2,m3"})
        calls = []

        def transport(body, timeout):
            calls.append(body["model"])
            r = replies.pop(0)
            if isinstance(r, Exception):
                raise r
            return {"choices": [{"message": {"content": r}, "finish_reason": "stop"}]}
        c.transport = transport
        return c, calls

    def test_fallback_order(self):
        c, calls = self.make([TimeoutError(), "不是 JSON", '{"ok":true}'])
        obj, model, ms = c.chat_json("s", "u")
        self.assertEqual((obj, model, calls), ({"ok": True}, "m3", ["m1", "m2", "m3"]))
        self.assertEqual(c.status()["failed"], 2)

    def test_all_fail(self):
        c, _ = self.make([TimeoutError(), TimeoutError(), TimeoutError()])
        with self.assertRaises(ai.Unavailable):
            c.chat_json("s", "u")

    def test_disabled_or_unconfigured(self):
        c = ai.Client(env={}, enabled=True)
        self.assertFalse(c.configured())
        with self.assertRaises(ai.Unavailable):
            c.chat_json("s", "u")
        c2, _ = self.make(['{"ok":true}'])
        c2.enabled = False
        with self.assertRaises(ai.Unavailable):
            c2.chat_json("s", "u")

    def test_status_never_contains_key(self):
        c = ai.Client(env={"LLM_BASE_URL": "https://example.invalid/v1", "LLM_API_KEY": "sk-secret-value-123456"})
        self.assertNotIn("sk-secret", repr(c.status()))

    def test_phrase_guard(self):
        c, _ = self.make(['{"text":"你本周排了 17 小时。"}'])
        text, model, _ = ai.phrase(c, "测试", ["本周排了 17 小时"])
        self.assertEqual(text, "你本周排了 17 小时。")
        c, _ = self.make(['{"text":"你本周排了 18 小时。"}', '{"text":"18"}', '{"text":"18"}'])
        with self.assertRaises(ai.Unavailable):
            ai.phrase(c, "测试", ["本周排了 17 小时"])
        c, _ = self.make(['{"text":"你本周排了三十小时。"}', '{"text":"x"}', '{"text":"x"}'])
        with self.assertRaises(ai.Unavailable):
            ai.phrase(c, "测试", ["本周排了 17 小时"])

    def test_numbers_in(self):
        self.assertIn("3", language.numbers_in("有三位伙伴"))
        self.assertIn("58.5", language.numbers_in("金额 58.50 元"))


if __name__ == "__main__":
    unittest.main()
