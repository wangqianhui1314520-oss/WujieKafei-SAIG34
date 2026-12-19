"""业务编排：排班、换班、计时、结算、培训、演示数据。HTTP 层只调用这里。"""
import hashlib
import json
import random
import threading
from datetime import timedelta

import checks
import clock
import model
import payroll
import scheduler
from clock import BJ, DAY_NAMES, at, day_label, hm, iso, md, parse_iso, week_start


class Error(Exception):
    def __init__(self, status, message, extra=None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.extra = extra or {}


class Service:
    def __init__(self, store, cafe=None, offset=None):
        self.store = store
        self.cafe = cafe or model.Cafe()
        self.lock = threading.RLock()
        if offset is None:
            clock.set_offset(int(store.kv_get("demoOffset", 0) or 0))
        else:
            clock.set_offset(int(offset))
            store.kv_set("demoOffset", int(offset))
        if not store.partners():
            self.seed()

    # ================= 基础数据 =================
    def partners(self):
        return self.store.partners()

    def partner(self, pid):
        p = self.store.partner(pid)
        if not p:
            raise Error(404, "找不到这位伙伴")
        return p

    def completed_map(self):
        done = {}
        for row in self.store.training():
            if row["completed"]:
                done.setdefault(row["partner"], set()).add(row["course"])
        return done

    def views(self):
        done = self.completed_map()
        return [model.view(p, done.get(p["id"], set()), self.cafe) for p in self.partners()]

    def view_of(self, pid):
        return next(v for v in self.views() if v["id"] == pid)

    def demand(self):
        return self.store.kv_get("demand") or self.cafe.raw["demand"]

    def need(self):
        return self.cafe.need(self.demand())

    def inputs_hash(self):
        parts = []
        for p in self.partners():
            parts.append([p["id"], p["availability"], p["dailyMaxH"], p["weeklyMaxH"], p["targetH"], p["maxContMin"], p["restMin"]])
        done = {k: sorted(v) for k, v in sorted(self.completed_map().items())}
        raw = json.dumps([parts, done, self.demand()], ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    # ================= 周 =================
    def this_week(self):
        return week_start(clock.now())

    def week(self, param):
        this = self.this_week()
        if param in (None, "", "this"):
            return this
        if param == "next":
            return this + timedelta(days=7)
        if param == "last":
            return this - timedelta(days=7)
        try:
            d = clock.parse_date(param)
        except ValueError:
            raise Error(400, "周参数不正确")
        return week_start(d)

    def cutoff_for(self, week):
        this = self.this_week()
        if week > this:
            return None
        if week < this:
            return 7 * 1440
        return int((clock.now() - at(week, 0)).total_seconds() // 60)

    def week_label(self, week):
        end = week + timedelta(days=6)
        this = self.this_week()
        tag = "本周" if week == this else "下周" if week == this + timedelta(days=7) else "上周" if week == this - timedelta(days=7) else ""
        return {"start": week.isoformat(), "end": end.isoformat(), "tag": tag,
                "text": f"{tag + ' · ' if tag else ''}{md(week)}–{md(end)}"}

    # ================= 排班 =================
    def _compute(self, week, locked, cutoff, runs=0):
        shifts = scheduler.plan_week(self.views(), self.cafe, self.need(), locked=locked, cutoff=cutoff)
        data = {"week": week.isoformat(), "generatedAt": iso(clock.now()), "inputs": self.inputs_hash(),
                "shifts": shifts, "runs": runs + 1, "locked": len(locked), "cutoff": cutoff}
        self.store.save_schedule(week.isoformat(), data)
        return data

    def schedule(self, week, create=True):
        data = self.store.schedule(week.isoformat())
        if data is None and create:
            if week < self.this_week() - timedelta(days=7):
                return {"week": week.isoformat(), "shifts": [], "inputs": "", "runs": 0, "generatedAt": None}
            with self.lock:
                data = self.store.schedule(week.isoformat()) or self._compute(week, [], None)
        return data

    def rerun(self, week):
        if week < self.this_week():
            raise Error(409, "已经过去的一周不能重排")
        with self.lock:
            old = self.store.schedule(week.isoformat())
            cutoff = self.cutoff_for(week) if week == self.this_week() else None
            locked = []
            if old and cutoff is not None:
                locked = [dict(sh, locked=True) for sh in old["shifts"] if sh["day"] * 1440 + sh["start"] < cutoff]
            data = self._compute(week, locked, cutoff, runs=(old or {}).get("runs", 0))
            self.store.log(iso(clock.now()), "rerun", None, f"{week.isoformat()} 保留已开始的班 {len(locked)} 个")
            return data

    def shift_out(self, sh, week, names, valid=None, cutoff=None):
        d = week + timedelta(days=sh["day"])
        return {
            "id": sh["id"], "partner": sh["partner"], "partnerName": names.get(sh["partner"], sh["partner"]),
            "day": sh["day"], "dayName": DAY_NAMES[sh["day"]], "date": d.isoformat(), "dateText": md(d),
            "station": sh["station"], "stationName": self.cafe.station_name(sh["station"]),
            "start": hm(sh["start"]), "end": hm(sh["end"]), "startMin": sh["start"], "endMin": sh["end"],
            "hours": (sh["end"] - sh["start"]) / 60, "locked": bool(sh.get("locked")),
            "manual": bool((sh.get("why") or {}).get("manual")), "valid": valid,
            "past": cutoff is not None and sh["day"] * 1440 + sh["start"] < cutoff,
        }

    def need_rows(self, need):
        rows = []
        for d in range(7):
            for s in self.cafe.station_ids:
                row = need[(d, s)]
                t = 0
                while t < self.cafe.T:
                    if not row[t]:
                        t += 1
                        continue
                    u = t
                    while u < self.cafe.T and row[u] == row[t]:
                        u += 1
                    rows.append({"day": d, "station": s, "start": self.cafe.slot_start(t), "end": self.cafe.slot_start(u), "count": row[t]})
                    t = u
        return rows

    def report(self, week):
        data = self.schedule(week)
        views = self.views()
        need = self.need()
        cutoff = self.cutoff_for(week)
        rep = checks.validate(data["shifts"], views, self.cafe, need, cutoff)
        names = {p["id"]: p["name"] for p in self.partners()}
        for g in rep["gaps"]:
            g.update({"dayName": DAY_NAMES[g["day"]], "stationName": self.cafe.station_name(g["station"]),
                      "startText": hm(g["start"]), "endText": hm(g["end"])})
            g["suggestions"] = [] if g["past"] else scheduler.suggestions(g, views, data["shifts"], self.cafe, need)
            for s in g["suggestions"]:
                s["startText"], s["endText"] = hm(s["start"]), hm(s["end"])
        for f in rep["fairness"]:
            f["stationNames"] = [self.cafe.station_name(s) for s in f["stations"]]
        return {
            "week": self.week_label(week),
            "generatedAt": data.get("generatedAt"),
            "runs": data.get("runs", 0),
            "locked": data.get("locked", 0),
            "stale": bool(data.get("inputs")) and data.get("inputs") != self.inputs_hash(),
            "editable": week >= self.this_week(),
            "shifts": [self.shift_out(sh, week, names, rep["perShift"].get(sh["id"]), cutoff) for sh in data["shifts"]],
            "need": self.need_rows(need),
            "report": {k: v for k, v in rep.items() if k != "perShift"},
            "stations": [{"id": s["id"], "name": s["name"]} for s in self.cafe.stations],
            "open": hm(self.cafe.open), "close": hm(self.cafe.close),
        }

    def _find_shift(self, data, shift_id):
        sh = next((x for x in data["shifts"] if x["id"] == shift_id), None)
        if not sh:
            raise Error(404, "找不到这个班次")
        return sh

    def swap_options(self, week, shift_id):
        data = self.schedule(week)
        sh = self._find_shift(data, shift_id)
        out = []
        for v in self.views():
            if v["id"] == sh["partner"]:
                continue
            others = [o for o in data["shifts"] if o["partner"] == v["id"] and o["id"] != shift_id]
            result = checks.check_shift(dict(sh, partner=v["id"]), v, others, self.cafe)
            fails = [x for x in result if not x["ok"]]
            out.append({"partner": v["id"], "name": v["name"], "ok": not fails,
                        "fails": [x["label"] + "：" + x["detail"] for x in fails], "checks": result})
        out.sort(key=lambda x: (not x["ok"], len(x["fails"]), x["partner"]))
        return out

    def swap(self, week, shift_id, to_pid):
        if week < self.this_week():
            raise Error(409, "已经过去的一周不能调整")
        with self.lock:
            data = self.schedule(week)
            sh = self._find_shift(data, shift_id)
            if sh.get("locked") or (week == self.this_week() and sh["day"] * 1440 + sh["start"] < self.cutoff_for(week)):
                raise Error(409, "这个班已经开始或已经过去，不能再换人")
            v = self.view_of(to_pid)
            others = [o for o in data["shifts"] if o["partner"] == to_pid and o["id"] != shift_id]
            result = checks.check_shift(dict(sh, partner=to_pid), v, others, self.cafe)
            if not all(x["ok"] for x in result):
                return {"ok": False, "checks": result, "message": "换班未通过核验，没有保存。"}
            before = sh["partner"]
            sh["partner"] = to_pid
            sh["why"] = {"manual": True, "from": before, "at": iso(clock.now())}
            self.store.save_schedule(week.isoformat(), data)
            self.store.log(iso(clock.now()), "swap", to_pid, f"{shift_id} {before}→{to_pid}")
            return {"ok": True, "checks": result}

    def assign(self, week, day, station, start, end, pid):
        if week < self.this_week():
            raise Error(409, "已经过去的一周不能调整")
        if station not in self.cafe.station_ids or not (0 <= day <= 6):
            raise Error(400, "岗位或日期不正确")
        with self.lock:
            data = self.schedule(week)
            cutoff = self.cutoff_for(week)
            if cutoff is not None and day * 1440 + start < cutoff:
                raise Error(409, "这个时间已经过去")
            v = self.view_of(pid)
            new = {"partner": pid, "day": day, "station": station, "start": start, "end": end}
            others = [o for o in data["shifts"] if o["partner"] == pid]
            result = checks.check_shift(new, v, others, self.cafe)
            if not all(x["ok"] for x in result):
                return {"ok": False, "checks": result, "message": "指派未通过核验，没有保存。"}
            used = {x["id"] for x in data["shifts"]}
            n = 1
            while f"s{n:03d}" in used:
                n += 1
            new.update(id=f"s{n:03d}", why={"manual": True, "at": iso(clock.now())})
            data["shifts"].append(new)
            data["shifts"].sort(key=lambda x: (x["day"], x["start"], self.cafe.station_ids.index(x["station"]), x["partner"]))
            self.store.save_schedule(week.isoformat(), data)
            self.store.log(iso(clock.now()), "assign", pid, f"{DAY_NAMES[day]} {station} {hm(start)}-{hm(end)}")
            return {"ok": True, "checks": result, "id": new["id"]}

    def explain(self, week, shift_id, pid=None):
        data = self.schedule(week)
        sh = self._find_shift(data, shift_id)
        if pid and sh["partner"] != pid:
            raise Error(403, "只能查看自己的班次")
        facts = scheduler.explain_facts(sh, self.view_of(sh["partner"]), self.cafe, self.need(), data["shifts"])
        facts["partnerName"] = self.partner(sh["partner"])["name"]
        return facts

    def partner_shifts(self, pid, week):
        data = self.schedule(week)
        names = {p["id"]: p["name"] for p in self.partners()}
        return [self.shift_out(sh, week, names) for sh in data["shifts"] if sh["partner"] == pid]

    def shift_spans(self, pid, week):
        data = self.store.schedule(week.isoformat())
        if not data:
            return []
        out = []
        for sh in data["shifts"]:
            if sh["partner"] == pid:
                d = week + timedelta(days=sh["day"])
                out.append((at(d, sh["start"]), at(d, sh["end"])))
        return out

    # ================= 伙伴资料 =================
    def update_availability(self, pid, availability, limits=None):
        p = self.partner(pid)
        p["availability"] = model.normalize_availability(availability, self.cafe)
        if limits:
            p.update(model.validate_limits(limits))
            if p["targetH"] > p["weeklyMaxH"]:
                p["targetH"] = p["weeklyMaxH"]
        self.store.save_partner(p)
        self.store.log(iso(clock.now()), "availability", pid, model.availability_text(p["availability"]))
        return p

    def update_assist(self, pid, assist):
        p = self.partner(pid)
        p["assist"] = [a for a in model.ASSIST_OPTIONS if a in (assist or [])]
        self.store.save_partner(p)
        return p

    # ================= 计时 =================
    def clock_state(self, pid):
        now = clock.now()
        sessions = self.store.open_sessions(pid)
        current = None
        stale = []
        for s in sessions:
            if payroll.status_of(s, now, self.cafe.forgot_hours) == "pending":
                stale.append(s)
            else:
                current = s
        state = "off"
        info = {}
        if current:
            start = parse_iso(current["start"])
            on_break = bool(current["breaks"]) and current["breaks"][-1][1] is None
            state = "break" if on_break else "working"
            pay = payroll.session_pay(start, max(now, start), current["breaks"], self.partner(pid)["wage"], self.cafe.paid_break)
            info = {"sessionId": current["id"], "since": start.strftime("%H:%M"), "sinceIso": iso(start),
                    "breakSeconds": pay["breakSeconds"], "workedMin": pay["minutes"], "breakMin": pay["breakSeconds"] // 60,
                    "breakSince": parse_iso(current["breaks"][-1][0]).strftime("%H:%M") if on_break else None}
        return {"state": state, **info,
                "pending": [{"id": s["id"], "start": parse_iso(s["start"]).strftime("%H:%M"),
                             "date": day_label(parse_iso(s["start"]).date())} for s in stale],
                "now": iso(now), "nowText": now.strftime("%H:%M")}

    def today_shifts(self, pid):
        now = clock.now()
        week = week_start(now)
        return [s for s in self.partner_shifts(pid, week) if s["date"] == now.date().isoformat()]

    def next_shift(self, pid):
        now = clock.now()
        week = week_start(now)
        minute = now.hour * 60 + now.minute
        for wk in (week, week + timedelta(days=7)):
            for s in self.partner_shifts(pid, wk):
                d = clock.parse_date(s["date"])
                if d > now.date() or (d == now.date() and s["endMin"] > minute):
                    return s
        return None

    def clock_action(self, pid, action, via="button"):
        if action not in ("in", "break_start", "break_end", "out"):
            raise Error(400, "未知操作")
        with self.lock:
            now = clock.now()
            p = self.partner(pid)
            st = self.clock_state(pid)
            demo = clock.offset() != 0
            if action == "in":
                if st["state"] != "off":
                    raise Error(409, f"你已经在岗了（{st['since']} 起）")
                sid = self.store.add_session(pid, iso(now), demo=demo)
                today = self.today_shifts(pid)
                if today:
                    tip = "今天的班：" + "；".join(f"{s['stationName']} {s['start']}–{s['end']}" for s in today) + "。"
                    minute = now.hour * 60 + now.minute
                    if not any(s["startMin"] - 30 <= minute < s["endMin"] for s in today):
                        tip += "现在不在排班时间内，照常计薪，结算单会注明「排班外」。"
                else:
                    tip = "今天没有排班，这次上岗会标注为排班外，照常计薪。"
                msg = f"已上岗，时间 {now.strftime('%H:%M')}。{tip}"
                if st["pending"]:
                    msg += f"上一次（{st['pending'][0]['date']} {st['pending'][0]['start']}）没有下岗记录，已交给店长确认，不影响这次上岗。"
            else:
                if st["state"] == "off":
                    raise Error(409, "你现在没有上岗")
                sess = self.store.session(st["sessionId"])
                breaks = sess["breaks"]
                if action == "break_start":
                    if st["state"] == "break":
                        raise Error(409, f"你已经在休息了（{st['breakSince']} 起）")
                    breaks.append([iso(now), None])
                    self.store.update_session(sess["id"], breaks=breaks)
                    used = sum(int((parse_iso(b[1]) - parse_iso(b[0])).total_seconds()) for b in breaks if b[1])
                    left = max(0, self.cafe.paid_break * 60 - used) // 60
                    msg = f"开始休息，时间 {now.strftime('%H:%M')}。这段上岗还有 {left} 分钟休息照常计薪。"
                elif action == "break_end":
                    if st["state"] != "break":
                        raise Error(409, "你现在没有在休息")
                    breaks[-1][1] = iso(now)
                    self.store.update_session(sess["id"], breaks=breaks)
                    mins = int((now - parse_iso(breaks[-1][0])).total_seconds() // 60)
                    msg = f"休息结束，这次休息 {mins} 分钟。继续上岗。"
                else:
                    if breaks and breaks[-1][1] is None:
                        breaks[-1][1] = iso(now)
                    self.store.update_session(sess["id"], breaks=breaks, end=iso(now), status="closed")
                    start = parse_iso(sess["start"])
                    pay = payroll.session_pay(start, now, breaks, p["wage"], self.cafe.paid_break)
                    msg = (f"已下岗，时间 {now.strftime('%H:%M')}。这段计薪 {clock.duration_text(pay['minutes'])}，"
                           f"金额 {pay['amount']:.2f} 元。")
            self.store.log(iso(now), "clock_" + action, pid, via)
            return {"message": msg, "clock": self.clock_state(pid)}

    # ================= 结算 =================
    def statement(self, pid, week):
        p = self.partner(pid)
        return payroll.statement(p, self.store.sessions(pid), self.store.training(pid), week, clock.now(), self.cafe,
                                 self.shift_spans(pid, week))

    def team(self, week):
        rows = [self.statement(p["id"], week) for p in self.partners()]
        total = sum(float(r["totals"]["amount"]) for r in rows)
        return {"week": self.week_label(week), "rows": rows,
                "total": f"{payroll.money(sum((payroll.money(r['totals']['amount']) for r in rows), payroll.money(0))):.2f}",
                "totalFloat": total, "rules": payroll.rules_text(self.cafe)}

    def pending(self):
        now = clock.now()
        names = {p["id"]: p["name"] for p in self.partners()}
        out = []
        for s in self.store.sessions():
            if s["end"] is None and payroll.status_of(s, now, self.cafe.forgot_hours) == "pending":
                start = parse_iso(s["start"])
                spans = self.shift_spans(s["partner"], week_start(start))
                planned = next((b for a, b in spans if a <= start + timedelta(hours=1) and start - timedelta(hours=1) <= b and a.date() == start.date()), None)
                out.append({"id": s["id"], "partner": s["partner"], "name": names.get(s["partner"], s["partner"]),
                            "date": start.date().isoformat(), "dateText": day_label(start.date()),
                            "start": start.strftime("%H:%M"), "plannedEnd": planned.strftime("%H:%M") if planned else None,
                            "breaks": len(s["breaks"])})
        return out

    def resolve(self, session_id, end_hm, note=""):
        with self.lock:
            s = self.store.session(session_id)
            if not s or s["end"] is not None:
                raise Error(404, "找不到待确认的记录")
            now = clock.now()
            if payroll.status_of(s, now, self.cafe.forgot_hours) != "pending":
                raise Error(409, "这段上岗还在进行中，不需要确认")
            start = parse_iso(s["start"])
            try:
                end = at(start.date(), clock.parse_hm(end_hm))
            except (ValueError, TypeError):
                raise Error(400, "下岗时间格式应为 HH:MM")
            if end <= start:
                raise Error(400, "下岗时间不能早于上岗时间")
            if end - start > timedelta(hours=self.cafe.forgot_hours):
                raise Error(400, f"一段上岗不能超过 {self.cafe.forgot_hours} 小时")
            if end > now:
                raise Error(400, "下岗时间不能晚于现在")
            breaks = [[b[0], b[1] or iso(end)] for b in s["breaks"] if parse_iso(b[0]) < end]
            text = "店长确认下岗时间 " + end.strftime("%H:%M") + ("：" + note.strip()[:60] if note and note.strip() else "")
            self.store.update_session(session_id, end=iso(end), status="resolved", breaks=breaks, note=text)
            self.store.log(iso(now), "resolve", s["partner"], text)
            p = self.partner(s["partner"])
            pay = payroll.session_pay(start, end, breaks, p["wage"], self.cafe.paid_break)
            return {"message": f"已确认：{p['name']} {day_label(start.date())} {start.strftime('%H:%M')}–{end.strftime('%H:%M')}，"
                               f"计薪 {pay['minutes']} 分钟，{pay['amount']:.2f} 元。"}

    # ================= 培训 =================
    def courses(self, pid):
        recs = {r["course"]: r for r in self.store.training(pid)}
        out = []
        for c in self.cafe.courses:
            r = recs.get(c["id"]) or {}
            status = "done" if r.get("completed") else "started" if r.get("started") else "todo"
            out.append({
                "id": c["id"], "title": c["title"], "minutes": c["minutes"], "summary": c["summary"],
                "status": status,
                "started": day_label(parse_iso(r["started"]).date()) + " " + parse_iso(r["started"]).strftime("%H:%M") if r.get("started") else None,
                "completed": day_label(parse_iso(r["completed"]).date()) + " " + parse_iso(r["completed"]).strftime("%H:%M") if r.get("completed") else None,
                "unlocks": [s["name"] for s in self.cafe.stations if c["id"] in s["courses"]],
            })
        return out

    def course_detail(self, pid, cid):
        c = self.cafe.course_by_id.get(cid)
        if not c:
            raise Error(404, "找不到这门课")
        status = next(x for x in self.courses(pid) if x["id"] == cid)
        quiz = [{"q": x["q"], "options": x["options"]} for x in c["quiz"]]
        return {**status, "sections": c["sections"], "quiz": quiz}

    def start_course(self, pid, cid):
        if cid not in self.cafe.course_by_id:
            raise Error(404, "找不到这门课")
        now = clock.now()
        self.store.start_course(pid, cid, iso(now))
        self.store.log(iso(now), "course_start", pid, cid)
        return {"message": f"开始学习「{self.cafe.course_title(cid)}」，打卡时间 {now.strftime('%H:%M')}。"}

    def complete_course(self, pid, cid, answers):
        c = self.cafe.course_by_id.get(cid)
        if not c:
            raise Error(404, "找不到这门课")
        if not isinstance(answers, list) or len(answers) != len(c["quiz"]):
            raise Error(400, "请先回答确认题")
        wrong = [i for i, q in enumerate(c["quiz"]) if answers[i] != q["answer"]]
        if wrong:
            return {"ok": False, "wrong": wrong, "explain": [c["quiz"][i]["explain"] for i in wrong],
                    "message": "确认题还有没答对的，看一下提示再试一次。"}
        with self.lock:
            done = self.completed_map().get(pid, set())
            if cid in done:
                return {"ok": True, "already": True, "unlocked": [], "message": f"「{c['title']}」之前已经完成打卡。"}
            before = set(self.cafe.trained(done))
            now = clock.now()
            self.store.complete_course(pid, cid, iso(now))
            after = set(self.cafe.trained(done | {cid}))
            unlocked = [self.cafe.station_name(s) for s in self.cafe.station_ids if s in after - before]
            self.store.log(iso(now), "course_done", pid, cid)
            msg = f"「{c['title']}」完成打卡，时间 {now.strftime('%H:%M')}，按标准时长 {c['minutes']} 分钟计入本周结算。"
            if unlocked:
                msg += "已解锁岗位：" + "、".join(unlocked) + "。店长重新排班时会把你算进去。"
            return {"ok": True, "unlocked": unlocked, "message": msg}

    # ================= 演示 =================
    def advance(self, minutes):
        minutes = int(minutes)
        if minutes not in (15, 30, 60, 120, -15, -30, -60, -120) and minutes != 0:
            raise Error(400, "只能快进 15/30/60/120 分钟")
        new = clock.offset() + minutes * 60
        if not -86400 <= new <= 2 * 86400:
            raise Error(400, "演示时钟最多比真实时间快 48 小时")
        clock.set_offset(new)
        self.store.kv_set("demoOffset", new)
        return self.demo_state()

    def reset_clock(self):
        clock.set_offset(0)
        self.store.kv_set("demoOffset", 0)
        return self.demo_state()

    def demo_state(self):
        off = clock.offset()
        return {"offsetMin": off // 60, "now": iso(clock.now()), "nowText": clock.now().strftime("%m月%d日 %H:%M"),
                "real": clock.real_now().strftime("%H:%M")}

    def seed(self):
        with self.lock:
            self.store.wipe()
            self.store.kv_set("demoOffset", clock.offset())
            now = clock.now()
            for raw in model.load_json("partners.json"):
                p = dict(raw)
                courses = p.pop("courses", {})
                progress = p.pop("inProgress", [])
                self.store.save_partner(p)
                for cid, when in courses.items():
                    if when == "lastweek":  # 上周三上午完成，演示上周结算单里的培训计薪
                        dt = at(week_start(now) - timedelta(days=5), 10 * 60 + 15)
                    else:
                        dt = at(clock.parse_date(when), 19 * 60)
                    self.store.complete_course(p["id"], cid, iso(dt), paid=True)
                for cid in progress:
                    self.store.start_course(p["id"], cid, iso(at(now.date() - timedelta(days=2), 16 * 60)))
            self.store.kv_set("demand", self.cafe.raw["demand"])
            this = week_start(now)
            for wk in (this - timedelta(days=7), this, this + timedelta(days=7)):
                self._compute(wk, [], None)
            self._seed_sessions(this, now)
            self.store.kv_set("seededAt", iso(now))
            self.store.log(iso(now), "seed", None, "演示数据")

    def _seed_sessions(self, this, now):
        today = now.date()
        wages = {p["id"]: p["wage"] for p in self.partners()}
        past = []
        for wk in (this - timedelta(days=7), this):
            data = self.store.schedule(wk.isoformat())
            for sh in data["shifts"]:
                d = wk + timedelta(days=sh["day"])
                if d < today and sh["partner"] in wages:
                    past.append((d, sh))
        past.sort(key=lambda x: (x[0], x[1]["start"], x[1]["partner"]))
        forgot = None
        for d, sh in reversed(past):
            if sh["partner"] == "P04":
                forgot = (d, sh["id"])
                break
        if forgot is None and past:
            forgot = (past[-1][0], past[-1][1]["id"])
        for d, sh in past:
            rng = random.Random(f"{sh['partner']}|{d.isoformat()}|{sh['start']}|{sh['station']}")
            st = at(d, sh["start"]) + timedelta(seconds=rng.randint(-360, 200))
            en = at(d, sh["end"]) + timedelta(seconds=rng.randint(-150, 480))
            breaks = []
            length = sh["end"] - sh["start"]
            if length >= 150:
                mid = st + timedelta(minutes=length // 2 - 10, seconds=rng.randint(0, 600))
                dur = rng.randint(8 * 60, 14 * 60 + 59)
                if rng.random() < 0.2:
                    dur = rng.randint(19 * 60, 27 * 60)
                breaks.append([iso(mid), iso(mid + timedelta(seconds=dur))])
            if forgot and (d, sh["id"]) == forgot:
                self.store.add_session(sh["partner"], iso(st), None, breaks, "open", "", False, True)
            else:
                self.store.add_session(sh["partner"], iso(st), iso(en), breaks, "closed", "", False, True)
