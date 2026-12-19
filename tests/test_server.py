import http.cookiejar
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import helpers  # noqa: F401

import ai
import clock
import server


class FakeGateway:
    """假的 OpenAI 兼容网关：按顺序返回预设内容，用来测 AI 路径和兜底。"""

    def __init__(self):
        self.replies = []
        self.calls = []

    def __call__(self, body, timeout):
        self.calls.append(body["model"])
        if not self.replies:
            raise TimeoutError()
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return {"choices": [{"message": {"content": r}, "finish_reason": "stop"}]}


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.fake = FakeGateway()
        client = ai.Client(env={"LLM_MODEL": "m1", "LLM_FALLBACK_MODELS": "m2"})
        client.transport = cls.fake
        real = clock.real_now()
        start = clock.at(real.date(), 10 * 60)
        app = server.make_app(cls.tmp.name, ai_client=client)
        app.sv.store.kv_set("demoOffset", int((start - real).total_seconds()))
        clock.set_offset(int((start - real).total_seconds()))
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        server.APP.sv.store.close()
        clock.set_offset(0)
        cls.tmp.cleanup()

    def client(self):
        jar = http.cookiejar.CookieJar()
        op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar), urllib.request.ProxyHandler({}))

        def call(method, path, body=None, headers=None):
            data = json.dumps(body).encode() if body is not None else None
            h = {"Content-Type": "application/json"} if data else {}
            h.update(headers or {})
            req = urllib.request.Request(self.base + path, data=data, method=method, headers=h)
            try:
                with op.open(req, timeout=30) as r:
                    raw = r.read()
                    kind = r.headers.get("Content-Type", "")
                    return r.status, json.loads(raw) if "json" in kind else raw.decode("utf-8")
            except urllib.error.HTTPError as e:
                with e:
                    return e.code, json.loads(e.read() or b"{}")
        return call

    def login(self, **body):
        call = self.client()
        self.assertEqual(call("POST", "/api/session", body)[0], 200)
        return call

    # ---- 权限与隐私 ----
    def test_permissions(self):
        anon = self.client()
        self.assertEqual(anon("GET", "/api/me")[0], 401)
        p = self.login(role="partner", partner="P01")
        self.assertEqual(p("GET", "/api/schedule")[0], 403)
        self.assertEqual(p("GET", "/api/partners")[0], 403)
        self.assertEqual(p("POST", "/api/demo/reset")[0], 403)
        s, st = p("GET", "/api/pay?week=this&partner=P02")
        self.assertEqual((s, st["partner"]), (200, "P01"))  # 伙伴只能看自己的结算
        s, me = p("GET", "/api/me")
        self.assertNotIn("availability", json.dumps(p("GET", "/api/state")[1]["partners"], ensure_ascii=False))
        m = self.login(role="manager")
        self.assertEqual(m("POST", "/api/clock", {"action": "in"})[0], 403)
        s, team = m("GET", "/api/partners")
        self.assertEqual(len(team["partners"]), 20)
        self.assertIn("assist", team["partners"][0])

    def test_cross_origin_post_rejected(self):
        p = self.login(role="partner", partner="P02")
        s, _ = p("POST", "/api/clock", {"action": "in"}, headers={"Origin": "http://evil.example"})
        self.assertEqual(s, 403)

    def test_availability_needs_confirmation_and_consent(self):
        p = self.login(role="partner", partner="P03")
        s, me = p("GET", "/api/me")
        av = me["profile"]["availability"]
        self.assertEqual(p("PUT", "/api/availability", {"availability": av})[0], 400)
        self.assertEqual(p("PUT", "/api/availability", {"availability": av, "confirmed": True})[0], 200)
        m = self.login(role="manager")
        self.assertEqual(m("PUT", "/api/availability?partner=P03", {"availability": av, "confirmed": True})[0], 400)
        self.assertEqual(m("PUT", "/api/availability?partner=P03", {"availability": av, "confirmed": True, "consent": True})[0], 200)

    def test_swap_refused_with_reasons(self):
        m = self.login(role="manager")
        s, rep = m("GET", "/api/schedule?week=next")
        shift = next(x for x in rep["shifts"] if x["station"] == "barista")
        s, opts = m("GET", f"/api/schedule/options?week=next&shift={shift['id']}")
        bad = next(o for o in opts["options"] if not o["ok"])
        s, r = m("POST", "/api/schedule/swap", {"week": "next", "shift": shift["id"], "partner": bad["partner"]})
        self.assertEqual(s, 200)
        self.assertFalse(r["ok"])
        self.assertTrue(any(not c["ok"] for c in r["checks"]))

    # ---- AI 路径与兜底 ----
    def test_ai_intent_and_fallbacks(self):
        p = self.login(role="partner", partner="P05")
        self.fake.replies = ['```json\n{"intent":"next_shift"}\n```']
        s, r = p("POST", "/api/command", {"text": "我啥时候该干活"})
        self.assertEqual((r["intent"], r["source"]["kind"], r["source"]["model"]), ("next_shift", "ai", "m1"))
        self.fake.replies = ['{"intent":"transfer_money"}', '{"intent":"transfer_money"}']
        s, r = p("POST", "/api/command", {"text": "帮我转账"})
        self.assertEqual((r["intent"], r["source"]["kind"]), ("unknown", "rule"))
        self.fake.replies = [TimeoutError(), '{"intent":"week_pay"}']
        s, r = p("POST", "/api/command", {"text": "这礼拜进账多少"})
        self.assertEqual((r["intent"], r["source"]["model"]), ("week_pay", "m2"))  # 主模型超时，换备用

    def test_ai_explanation_guards(self):
        p = self.login(role="partner", partner="P01")
        s, sh = p("GET", "/api/my/shifts?week=this")
        sid = sh["shifts"][0]["id"]
        self.fake.replies = ['{"text":"这个班在你的时段内，本周你一共能拿 999 元。"}', '{"text":"同样多出 999。"}']
        s, r = p("GET", f"/api/explain?week=this&shift={sid}")
        self.assertEqual(r["source"]["kind"], "rule")  # 出现事实之外的数字 → 拒用
        self.fake.replies = ['{"text":"她的时段刚好合适。"}', '{"text":"他也合适。"}']
        s, r = p("GET", f"/api/explain?week=this&shift={sid}")
        self.assertEqual(r["source"]["kind"], "rule")  # 性别代词 → 拒用
        self.fake.replies = ['{"text":"这个班在你填的可工作时段里，你也完成了需要的培训。"}']
        s, r = p("GET", f"/api/explain?week=this&shift={sid}")
        self.assertEqual(r["source"]["kind"], "ai")
        self.assertTrue(r["lines"])

    def test_ai_availability_validated(self):
        p = self.login(role="partner", partner="P06")
        self.fake.replies = ['{"days":{"mon":[["14:00","18:00"]],"funday":[]},"unclear":[]}', '{"days":"nope"}']
        s, r = p("POST", "/api/availability/parse", {"text": "周一下午两点到六点"})
        self.assertEqual(r["source"]["kind"], "rule")
        self.assertEqual(r["days"]["mon"], [["14:00", "18:00"]])
        self.fake.replies = ['{"days":{"tue":[["13:10","18:00"]],"sun":[]},"unclear":[],"note":"周二下午可以，周日不行"}']
        s, r = p("POST", "/api/availability/parse", {"text": "周二下午一点十分到六点，周日不行"})
        self.assertEqual(r["source"]["kind"], "ai")
        self.assertEqual(r["days"]["tue"], [["13:30", "18:00"]])  # 起点向后取整到半小时，不超出原话

    def test_ask_with_ai_off(self):
        m = self.login(role="manager")
        server.APP.ai.enabled = False
        try:
            s, r = m("POST", "/api/ask", {"question": "周二下午谁能顶迎宾？"})
            self.assertEqual(r["source"]["parse"]["kind"], "rule")
            self.assertEqual(r["source"]["answer"]["kind"], "rule")
            self.assertIn("周二", r["answer"])
            self.assertTrue(r["facts"])
        finally:
            server.APP.ai.enabled = True

    def test_static_and_headers(self):
        req = urllib.request.Request(self.base + "/")
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req) as r:
            self.assertEqual(r.status, 200)
            self.assertIn("default-src 'self'", r.headers["Content-Security-Policy"])
            html = r.read().decode("utf-8")
        self.assertIn('lang="zh-CN"', html)
        self.assertIn('class="skip"', html)


if __name__ == "__main__":
    unittest.main()
