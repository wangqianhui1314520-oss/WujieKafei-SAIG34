"""上岗计时与工资结算。全部由规则计算，AI 不参与。"""
import csv
import io
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from clock import BJ, day_label, parse_iso

RULES = [
    "计时以服务器时间为准，按秒累计；每一段上岗在结算时四舍五入到整分钟。",
    "每段上岗中，累计休息的前 {paid} 分钟照常计薪；超出 {paid} 分钟的部分不计薪。",
    "金额 = 计薪分钟 × 时薪 ÷ 60，四舍五入到分。每一行先算到分，合计等于各行相加。",
    "培训按课程标准时长计薪，每门课只计一次，记在完成打卡的那一天。",
    "上岗超过 {forgot} 小时没有下岗，或过了当天 24 点仍未下岗，这一段标为「待店长确认」，不自动计薪；店长填写实际下岗时间后才计入。",
    "排班外上岗照常计薪，结算单上注明「排班外」，方便店长核对。",
    "结算周期为周一 00:00 到周日 24:00（北京时间），按上岗时间所在的日期归入。",
]

STATUS_TEXT = {
    "closed": "已计入",
    "resolved": "店长已确认下岗时间，已计入",
    "pending": "待店长确认，未计入合计",
    "open": "进行中，下岗后计入",
}


def rules_text(cafe):
    return [r.format(paid=cafe.paid_break, forgot=cafe.forgot_hours) for r in RULES]


def money(value):
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def amount_for(minutes, wage):
    return money(Decimal(int(minutes)) * Decimal(str(wage)) / Decimal(60))


def break_seconds(start, end, breaks):
    total = 0
    for b in breaks:
        bs = parse_iso(b[0]) if isinstance(b[0], str) else b[0]
        be = b[1]
        if be is None:
            be = end
        elif isinstance(be, str):
            be = parse_iso(be)
        lo, hi = max(bs, start), min(be, end)
        if hi > lo:
            total += (hi - lo).total_seconds()
    return int(total)


def session_pay(start, end, breaks, wage, paid_break_min=15):
    """一段上岗的计薪。start/end 为带时区的 datetime。"""
    if end < start:
        raise ValueError("下岗时间早于上岗时间")
    gross = int((end - start).total_seconds())
    brk = min(break_seconds(start, end, breaks), gross)
    paid_brk = min(brk, paid_break_min * 60)
    unpaid = brk - paid_brk
    work = gross - unpaid
    minutes = int((Decimal(work) / Decimal(60)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    amount = amount_for(minutes, wage)
    return {
        "grossSeconds": gross,
        "breakSeconds": brk,
        "paidBreakSeconds": paid_brk,
        "unpaidBreakSeconds": unpaid,
        "workSeconds": work,
        "minutes": minutes,
        "amount": amount,
    }


def status_of(sess, now, forgot_hours=12):
    if sess.get("end"):
        return "resolved" if sess.get("status") == "resolved" else "closed"
    start = parse_iso(sess["start"])
    if now - start > timedelta(hours=forgot_hours) or start.astimezone(BJ).date() < now.astimezone(BJ).date():
        return "pending"
    return "open"


def _round_min(seconds):
    return int((Decimal(seconds) / Decimal(60)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def statement(partner, sessions, trainings, week_start, now, cafe, shift_spans=()):
    """某位伙伴某一周的结算单。shift_spans: 本周排班的 (开始, 结束) datetime 列表，用来标注「排班外」。"""
    wage = Decimal(str(partner["wage"]))
    week_end = week_start + timedelta(days=7)
    lines = []
    for sess in sorted(sessions, key=lambda x: x["start"]):
        start = parse_iso(sess["start"])
        if not (week_start <= start.date() < week_end):
            continue
        st = status_of(sess, now, cafe.forgot_hours)
        end = parse_iso(sess["end"]) if sess.get("end") else None
        breaks = sess.get("breaks") or []
        calc_end = end or now
        pay = session_pay(start, max(calc_end, start), breaks, wage, cafe.paid_break)
        counted = st in ("closed", "resolved")
        off = bool(shift_spans) and not any(a < calc_end and start < b for a, b in shift_spans)
        lines.append({
            "kind": "work",
            "sessionId": sess.get("id"),
            "date": start.date().isoformat(),
            "dateText": day_label(start.date()),
            "start": start.strftime("%H:%M"),
            "end": end.strftime("%H:%M") if end else None,
            "breakMin": _round_min(pay["breakSeconds"]),
            "paidBreakMin": _round_min(pay["paidBreakSeconds"]),
            "unpaidBreakMin": _round_min(pay["unpaidBreakSeconds"]),
            "minutes": pay["minutes"] if st != "pending" else 0,
            "wage": f"{wage:.2f}",
            "amount": f"{pay['amount']:.2f}" if counted else "0.00",
            "formula": (f"{pay['minutes']} 分 × {wage:g} 元/时 ÷ 60 = {pay['amount']:.2f} 元" if counted else
                        ("已上岗 " + str(pay["minutes"]) + " 分，下岗后结算" if st == "open" else "缺下岗时间，待店长确认")),
            "status": st,
            "statusText": STATUS_TEXT[st],
            "counted": counted,
            "offSchedule": off,
            "note": sess.get("note") or "",
            "demo": bool(sess.get("demo")),
            "_amount": pay["amount"] if counted else Decimal(0),
            "_minutes": pay["minutes"] if counted else 0,
        })
    for tr in sorted(trainings, key=lambda x: x.get("completed") or ""):
        if not tr.get("completed") or not tr.get("paid", True):
            continue
        done = parse_iso(tr["completed"])
        if not (week_start <= done.date() < week_end):
            continue
        course = cafe.course_by_id.get(tr["course"])
        if not course:
            continue
        minutes = int(course["minutes"])
        amt = amount_for(minutes, wage)
        lines.append({
            "kind": "training",
            "sessionId": None,
            "date": done.date().isoformat(),
            "dateText": day_label(done.date()),
            "start": None, "end": done.strftime("%H:%M"),
            "breakMin": 0, "paidBreakMin": 0, "unpaidBreakMin": 0,
            "minutes": minutes,
            "wage": f"{wage:.2f}",
            "amount": f"{amt:.2f}",
            "formula": f"培训「{course['title']}」标准 {minutes} 分 × {wage:g} 元/时 ÷ 60 = {amt:.2f} 元",
            "status": "closed", "statusText": "已计入", "counted": True, "offSchedule": False,
            "note": f"培训：{course['title']}", "demo": False,
            "_amount": amt, "_minutes": minutes,
        })
    lines.sort(key=lambda x: (x["date"], x["start"] or x["end"] or ""))
    total_amount = sum((x["_amount"] for x in lines), Decimal(0))
    total_minutes = sum(x["_minutes"] for x in lines)
    work_minutes = sum(x["_minutes"] for x in lines if x["kind"] == "work")
    for x in lines:
        x.pop("_amount")
        x.pop("_minutes")
    return {
        "partner": partner["id"], "name": partner["name"], "wage": f"{wage:.2f}",
        "weekStart": week_start.isoformat(),
        "lines": lines,
        "totals": {
            "minutes": total_minutes, "workMinutes": work_minutes, "trainingMinutes": total_minutes - work_minutes,
            "amount": f"{money(total_amount):.2f}",
            "pending": sum(1 for x in lines if x["status"] == "pending"),
            "open": sum(1 for x in lines if x["status"] == "open"),
        },
    }


CSV_HEAD = ["伙伴编号", "伙伴（虚构）", "日期", "类型", "上岗", "下岗", "休息分钟", "带薪休息分钟", "不计薪休息分钟",
            "计薪分钟", "时薪（元）", "金额（元）", "状态", "说明"]


def csv_text(statements):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(CSV_HEAD)
    grand = Decimal(0)
    for st in statements:
        for x in st["lines"]:
            note = []
            if x["offSchedule"]:
                note.append("排班外")
            if x["demo"]:
                note.append("演示时钟")
            if x["note"]:
                note.append(x["note"])
            w.writerow([st["partner"], st["name"], x["date"], "培训" if x["kind"] == "training" else "上岗",
                        x["start"] or "", x["end"] or "", x["breakMin"], x["paidBreakMin"], x["unpaidBreakMin"],
                        x["minutes"] if x["counted"] else 0, x["wage"], x["amount"], x["statusText"], "；".join(note)])
        w.writerow([st["partner"], st["name"], "本周合计", "", "", "", "", "", "", st["totals"]["minutes"], st["wage"],
                    st["totals"]["amount"], f"待确认 {st['totals']['pending']} 段" if st["totals"]["pending"] else "", ""])
        grand += Decimal(st["totals"]["amount"])
    if len(statements) > 1:
        w.writerow(["", "全部伙伴", "本周合计", "", "", "", "", "", "", sum(s["totals"]["minutes"] for s in statements), "",
                    f"{money(grand):.2f}", "", ""])
    return "﻿" + buf.getvalue()
