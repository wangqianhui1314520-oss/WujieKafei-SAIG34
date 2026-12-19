import unittest

import helpers  # noqa: F401

import intents


class CommandTest(unittest.TestCase):
    CASES = {
        "上岗": "clock_in", "开始上班": "clock_in", "开工": "clock_in",
        "开始休息": "break_start", "我有点累想歇会儿": "break_start", "休息": "break_start",
        "结束休息": "break_end", "休息好了": "break_end", "我回来了": "break_end",
        "下岗": "clock_out", "下班了": "clock_out", "收工": "clock_out",
        "我今天几点上班": "today_shift", "今天的班": "today_shift", "明天的班呢": "next_shift",
        "这周我上几天班": "week_shifts", "这周挣了多少": "week_pay", "本周收入": "week_pay",
        "现在是什么状态": "status", "打开培训": "open_training", "打开结算单": "open_pay",
        "帮我放大字体": "font_up", "字小一点": "font_down", "打开高对比": "contrast_on", "关闭高对比": "contrast_off",
        "朗读本页": "read_page", "别读了": "stop_speaking", "帮助": "help", "确认": "confirm", "取消": "cancel",
    }

    def test_partner_commands(self):
        for text, intent in self.CASES.items():
            got = intents.parse_command(text, "partner")
            self.assertIsNotNone(got, text)
            self.assertEqual(got["intent"], intent, text)

    def test_question_is_not_an_action(self):
        self.assertEqual(intents.parse_command("我今天几点上班？", "partner")["intent"], "today_shift")
        self.assertNotEqual(intents.parse_command("我上岗了吗", "partner")["intent"], "clock_in")

    def test_unknown_goes_to_ai(self):
        self.assertIsNone(intents.parse_command("我想请个假", "partner"))

    def test_manager_commands(self):
        self.assertEqual(intents.parse_command("重新排班", "manager")["intent"], "run_schedule")
        q = intents.parse_command("周日晚上谁能顶吧台？", "manager")
        self.assertEqual(q["intent"], "ask")
        self.assertEqual(q["question"], "周日晚上谁能顶吧台？")
        self.assertEqual(intents.parse_command("打开排班表", "manager")["intent"], "open_schedule")


class AvailabilityTest(unittest.TestCase):
    def days(self, text):
        return intents.parse_availability(text)["days"]

    def test_ranges_and_negation(self):
        d = self.days("周一到周三下午两点到六点，周五上午九点到十二点，周末不行")
        for k in ("mon", "tue", "wed"):
            self.assertEqual(d[k], [["14:00", "18:00"]])
        self.assertEqual(d["fri"], [["09:00", "12:00"]])
        self.assertEqual(d["sat"], [])
        self.assertEqual(d["sun"], [])
        self.assertNotIn("thu", d)  # 没提到的天保持原样

    def test_after_and_whole_day(self):
        d = self.days("工作日晚上7点以后都可以，周日全天")
        self.assertEqual(d["mon"], [["19:00", "21:00"]])
        self.assertEqual(d["sun"], [["09:00", "21:00"]])

    def test_others_none(self):
        d = self.days("周二周四全天，其他时间没空")
        self.assertEqual(d["tue"], [["09:00", "21:00"]])
        self.assertEqual(d["mon"], [])
        self.assertEqual(len(d), 7)

    def test_half_hours_and_exclusion(self):
        self.assertEqual(self.days("周日下午三点半到晚上八点")["sun"], [["15:30", "20:00"]])
        self.assertEqual(self.days("周六10:30-15:00")["sat"], [["10:30", "15:00"]])
        d = self.days("除了周三，工作日上午十点到中午十二点")
        self.assertNotIn("wed", d)
        self.assertEqual(d["mon"], [["10:00", "12:00"]])


class QuestionTest(unittest.TestCase):
    P = [{"id": "P01", "name": "林小禾"}, {"id": "P04", "name": "王安然"}]

    def test_questions(self):
        q = intents.parse_question("周日晚上谁能顶吧台？", self.P, 4)
        self.assertEqual((q["type"], q["days"], q["start"], q["end"], q["station"]), ("cover", [6], 18 * 60, 21 * 60, "barista"))
        self.assertEqual(intents.parse_question("今天谁在班", self.P, 4)["days"], [4])
        self.assertEqual(intents.parse_question("哪些班没排满", self.P, 4)["type"], "gaps")
        self.assertEqual(intents.parse_question("小禾这周排了多少小时", self.P, 4)["partner"], "P01")
        self.assertEqual(intents.parse_question("王安然本周收入多少", self.P, 4)["type"], "pay")


if __name__ == "__main__":
    unittest.main()
