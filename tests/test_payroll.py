import csv
import io
import tempfile
import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import helpers  # noqa: F401  （把项目目录加入 sys.path）

import clock
import model
import payroll
from clock import BJ, iso


def t(day, hh, mm, ss=0):
    return datetime(2026, 12, day, hh, mm, ss, tzinfo=BJ)


class SessionPayTest(unittest.TestCase):
    def test_reference_case(self):
        # 09:58:20 上岗，10:30:00–10:50:30 休息（20 分 30 秒），12:18:50 下岗；时薪 26
        r = payroll.session_pay(t(16, 9, 58, 20), t(16, 12, 18, 50), [[iso(t(16, 10, 30)), iso(t(16, 10, 50, 30))]], 26)
        self.assertEqual(r["grossSeconds"], 8430)
        self.assertEqual(r["breakSeconds"], 1230)
        self.assertEqual(r["paidBreakSeconds"], 900)
        self.assertEqual(r["unpaidBreakSeconds"], 330)
        self.assertEqual(r["minutes"], 135)
        self.assertEqual(r["amount"], Decimal("58.50"))

    def test_short_break_fully_paid(self):
        r = payroll.session_pay(t(16, 14, 0), t(16, 16, 0), [[iso(t(16, 15, 0)), iso(t(16, 15, 10))]], 26)
        self.assertEqual(r["minutes"], 120)
        self.assertEqual(r["amount"], Decimal("52.00"))

    def test_several_breaks_share_one_15_minute_allowance(self):
        br = [[iso(t(16, 14, 30)), iso(t(16, 14, 40))], [iso(t(16, 15, 30)), iso(t(16, 15, 40))]]
        r = payroll.session_pay(t(16, 14, 0), t(16, 17, 0), br, 27)
        self.assertEqual(r["paidBreakSeconds"], 900)
        self.assertEqual(r["unpaidBreakSeconds"], 300)
        self.assertEqual(r["minutes"], 175)
        self.assertEqual(r["amount"], Decimal("78.75"))

    def test_open_break_is_closed_at_clock_out(self):
        r = payroll.session_pay(t(16, 14, 0), t(16, 15, 0), [[iso(t(16, 14, 30)), None]], 26)
        self.assertEqual(r["breakSeconds"], 1800)
        self.assertEqual(r["minutes"], 45)

    def test_round_half_up_to_minute(self):
        self.assertEqual(payroll.session_pay(t(16, 9, 0), t(16, 9, 0, 29), [], 26)["minutes"], 0)
        self.assertEqual(payroll.session_pay(t(16, 9, 0), t(16, 9, 0, 30), [], 26)["minutes"], 1)
        self.assertEqual(payroll.session_pay(t(16, 9, 0), t(16, 10, 29, 30), [], 26)["minutes"], 90)

    def test_amount_round_half_up_to_fen(self):
        self.assertEqual(payroll.amount_for(1, 26), Decimal("0.43"))
        self.assertEqual(payroll.amount_for(2, 26), Decimal("0.87"))
        self.assertEqual(payroll.amount_for(7, 27), Decimal("3.15"))
        self.assertEqual(payroll.amount_for(15, 26.5), Decimal("6.63"))  # 6.625 → 6.63

    def test_end_before_start_rejected(self):
        with self.assertRaises(ValueError):
            payroll.session_pay(t(16, 10, 0), t(16, 9, 0), [], 26)


class StatementTest(unittest.TestCase):
    def setUp(self):
        self.cafe = model.Cafe()
        self.p = {"id": "P99", "name": "测试伙伴（虚构）", "wage": 26}
        self.week = datetime(2026, 12, 14).date()
        self.now = t(18, 15, 0)

    def test_lines_totals_and_status(self):
        sessions = [
            {"id": 1, "start": iso(t(14, 9, 58, 20)), "end": iso(t(14, 12, 18, 50)), "breaks": [[iso(t(14, 10, 30)), iso(t(14, 10, 50, 30))]], "status": "closed"},
            {"id": 2, "start": iso(t(16, 17, 0)), "end": None, "breaks": [], "status": "open"},           # 忘记下岗 → 待确认
            {"id": 3, "start": iso(t(17, 13, 0)), "end": iso(t(17, 15, 0)), "breaks": [], "status": "resolved", "note": "店长确认"},
            {"id": 4, "start": iso(t(18, 14, 0)), "end": None, "breaks": [], "status": "open"},           # 今天进行中
            {"id": 5, "start": iso(t(13, 20, 0)), "end": iso(t(13, 21, 0)), "breaks": [], "status": "closed"},  # 上周日，不属于本周
        ]
        trainings = [{"course": "barista", "completed": iso(t(15, 11, 0)), "paid": 1}, {"course": "basics", "completed": iso(t(1, 11, 0)), "paid": 1}]
        st = payroll.statement(self.p, sessions, trainings, self.week, self.now, self.cafe)
        by = {x["sessionId"]: x for x in st["lines"] if x["kind"] == "work"}
        self.assertEqual(set(by), {1, 2, 3, 4})
        self.assertEqual(by[1]["amount"], "58.50")
        self.assertEqual(by[2]["status"], "pending")
        self.assertFalse(by[2]["counted"])
        self.assertEqual(by[3]["status"], "resolved")
        self.assertEqual(by[3]["amount"], "52.00")
        self.assertEqual(by[4]["status"], "open")
        self.assertFalse(by[4]["counted"])
        tr = [x for x in st["lines"] if x["kind"] == "training"]
        self.assertEqual(len(tr), 1)
        self.assertEqual(tr[0]["minutes"], 40)
        self.assertEqual(tr[0]["amount"], "17.33")
        self.assertEqual(st["totals"]["amount"], "127.83")  # 58.50 + 52.00 + 17.33
        self.assertEqual(st["totals"]["minutes"], 135 + 120 + 40)
        self.assertEqual(st["totals"]["pending"], 1)
        self.assertEqual(sum(Decimal(x["amount"]) for x in st["lines"] if x["counted"]), Decimal(st["totals"]["amount"]))

    def test_pending_rule(self):
        s = {"start": iso(t(18, 1, 0)), "end": None}
        self.assertEqual(payroll.status_of(s, t(18, 12, 59), 12), "open")
        self.assertEqual(payroll.status_of(s, t(18, 13, 1), 12), "pending")
        s2 = {"start": iso(t(17, 20, 0)), "end": None}
        self.assertEqual(payroll.status_of(s2, t(18, 0, 10), 12), "pending")  # 过了当天 24 点

    def test_off_schedule_flag(self):
        sessions = [{"id": 1, "start": iso(t(15, 18, 0)), "end": iso(t(15, 19, 0)), "breaks": [], "status": "closed"}]
        st = payroll.statement(self.p, sessions, [], self.week, self.now, self.cafe, [(t(15, 9, 0), t(15, 12, 0))])
        self.assertTrue(st["lines"][0]["offSchedule"])
        st = payroll.statement(self.p, sessions, [], self.week, self.now, self.cafe, [(t(15, 18, 0), t(15, 20, 0))])
        self.assertFalse(st["lines"][0]["offSchedule"])

    def test_csv_totals(self):
        sessions = [{"id": 1, "start": iso(t(14, 9, 0)), "end": iso(t(14, 11, 0)), "breaks": [], "status": "closed"}]
        st = payroll.statement(self.p, sessions, [], self.week, self.now, self.cafe)
        text = payroll.csv_text([st, st])
        self.assertTrue(text.startswith("﻿"))
        rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
        self.assertEqual(rows[0][0], "伙伴编号")
        self.assertEqual(rows[-1][1], "全部伙伴")
        self.assertEqual(rows[-1][11], "104.00")


class ClockFlowTest(unittest.TestCase):
    """经过服务层的完整流程：上岗 → 休息 → 下岗 → 待确认 → 店长确认。"""

    def setUp(self):
        from service import Service
        from store import Store
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "t.sqlite3")
        real = clock.real_now()
        # 演示时钟固定从今天 10:00 开始，避免测试跨过午夜
        off = int((clock.at(real.date(), 10 * 60) - real).total_seconds())
        self.sv = Service(self.store, offset=off)

    def tearDown(self):
        self.store.close()
        clock.set_offset(0)
        self.tmp.cleanup()

    def test_flow_and_errors(self):
        from service import Error
        sv = self.sv
        r = sv.clock_action("P01", "in")
        self.assertIn("已上岗", r["message"])
        with self.assertRaises(Error):
            sv.clock_action("P01", "in")
        with self.assertRaises(Error):
            sv.clock_action("P01", "break_end")
        sv.advance(60)
        sv.clock_action("P01", "break_start")
        sv.advance(30)
        sv.clock_action("P01", "break_end")
        sv.advance(60)
        out = sv.clock_action("P01", "out")
        self.assertIn("计薪 2 小时 15 分", out["message"])
        self.assertIn("58.50 元", out["message"])
        st = sv.statement("P01", clock.week_start(clock.now()))
        last = [x for x in st["lines"] if x["kind"] == "work"][-1]
        self.assertEqual((last["minutes"], last["amount"], last["paidBreakMin"], last["unpaidBreakMin"]), (135, "58.50", 15, 15))
        self.assertTrue(last["demo"])

    def test_pending_resolve(self):
        sv = self.sv
        pend = sv.pending()
        self.assertEqual(len(pend), 1)
        p = pend[0]
        msg = sv.resolve(p["id"], p["plannedEnd"] or "21:00", "本人说明已按时下岗")["message"]
        self.assertIn("已确认", msg)
        self.assertEqual(sv.pending(), [])


if __name__ == "__main__":
    unittest.main()
