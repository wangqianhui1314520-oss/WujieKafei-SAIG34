"""用语与无障碍的静态检查：界面文字不出现残障标签、怜悯或励志腔；页面结构满足读屏要求。"""
import re
import unittest

from helpers import ROOT

import language


class LanguageTest(unittest.TestCase):
    FILES = sorted(list((ROOT / "web").glob("*.html")) + list((ROOT / "web").glob("*.js")) +
                   list((ROOT / "data").glob("*.json")) + [ROOT / "payroll.py", ROOT / "scheduler.py", ROOT / "checks.py",
                                                         ROOT / "service.py", ROOT / "qa.py", ROOT / "server.py"])

    def test_no_banned_words_in_ui_text(self):
        for f in self.FILES:
            text = f.read_text(encoding="utf-8")
            self.assertEqual(language.banned_in(text), [], f.name)

    def test_no_gendered_pronoun_for_partners(self):
        for f in self.FILES:
            text = f.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"[他她](?!们)", text), f.name)

    def test_partner_data_has_no_health_fields(self):
        import json
        for p in json.loads((ROOT / "data" / "partners.json").read_text(encoding="utf-8")):
            keys = set(p)
            self.assertFalse(keys & {"diagnosis", "disability", "health", "condition", "type"}, p["id"])
            self.assertTrue(set(p["assist"]) <= {"读屏", "大字", "语音", "键盘", "高对比"}, p["id"])


class AccessibilityStaticTest(unittest.TestCase):
    def setUp(self):
        self.html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        self.js = "".join(f.read_text(encoding="utf-8") for f in (ROOT / "web").glob("*.js"))
        self.css = (ROOT / "web" / "app.css").read_text(encoding="utf-8")

    def test_landmarks_and_live_regions(self):
        for needle in ('lang="zh-CN"', 'class="skip" href="#main"', "<header", "<nav", 'aria-label="主导航"', "<main", "<footer",
                       'role="status" aria-live="polite"', 'role="alert"', 'aria-keyshortcuts="F2 Alt+V"', '<label for="cmd">'):
            self.assertIn(needle, self.html)

    def test_focus_contrast_motion(self):
        self.assertIn(":focus-visible", self.css)
        self.assertIn('html[data-contrast="high"]', self.css)
        self.assertIn('html[data-font="200"]', self.css)
        self.assertIn("prefers-reduced-motion", self.css)
        self.assertIn("forced-colors", self.css)

    def test_voice_and_keyboard(self):
        for needle in ("webkitSpeechRecognition", "speechSynthesis", "'zh-CN'", "F2", "aria-pressed", "role: 'tab'", "ArrowRight", "showModal"):
            self.assertIn(needle, self.js)

    def test_no_inline_handlers_or_styles_in_html(self):
        self.assertIsNone(re.search(r"\son[a-z]+=", self.html))
        self.assertNotIn("style=", self.html)


if __name__ == "__main__":
    unittest.main()
