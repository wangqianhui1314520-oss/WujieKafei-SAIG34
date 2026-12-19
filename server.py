"""无界咖啡馆 · 远程上岗排班（本机服务，默认只监听 127.0.0.1:8834）。

    python -B -X utf8 server.py --open          # 启动并打开浏览器
    python -B -X utf8 server.py --no-ai         # 关闭云端 AI，全部由规则完成
    python -B -X utf8 server.py --reset         # 重置为演示数据
"""
import argparse
import json
import secrets
import sys
import threading
import webbrowser
from datetime import timedelta
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import ai
import clock
import intents
import model
import payroll
import qa
from clock import DAY_KEYS, DAY_NAMES
from service import Error, Service
from store import Store

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/theme.css": ("theme.css", "text/css; charset=utf-8"),
    "/theme.js": ("theme.js", "text/javascript; charset=utf-8"),
    "/core.js": ("core.js", "text/javascript; charset=utf-8"),
    "/ui.js": ("ui.js", "text/javascript; charset=utf-8"),
    "/voice.js": ("voice.js", "text/javascript; charset=utf-8"),
    "/partner.js": ("partner.js", "text/javascript; charset=utf-8"),
    "/manager.js": ("manager.js", "text/javascript; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/tour.js": ("tour.js", "text/javascript; charset=utf-8"),
    "/cafe.png": ("cafe.png", "image/png"),
    "/stations.png": ("stations.png", "image/png"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
}
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
       "base-uri 'none'; frame-ancestors 'none'; form-action 'self'; object-src 'none'")


class App:
    def __init__(self, sv, ai_client):
        self.sv = sv
        self.ai = ai_client
        self.sessions = {}
        self.lock = threading.Lock()


APP = None


def ai_source(model_name, ms):
    return {"kind": "ai", "model": model_name, "ms": ms, "label": f"AI · {model_name}"}


def rule_source(reason=None):
    return {"kind": "rule", "label": "规则", "reason": reason}


def ai_reason():
    if not APP.ai.enabled:
        return "AI 已关闭"
    if not APP.ai.configured():
        return "没有配置 AI 密钥"
    return None


class Handler(BaseHTTPRequestHandler):
    server_version = "WujieCafe/1.0"
    sys_version = ""

    def log_message(self, *args):  # 不记录路径、参数和任何用户输入
        pass

    # ---------- 基础 ----------
    def send(self, status, body, kind="application/json; charset=utf-8", headers=None):
        if not isinstance(body, (bytes, bytearray)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Permissions-Policy", "microphone=(self), camera=(), geolocation=()")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def who(self):
        try:
            c = SimpleCookie(self.headers.get("Cookie", ""))
        except CookieError:
            return None
        sid = c.get("wjsid")
        return APP.sessions.get(sid.value) if sid else None

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 65536:
            raise Error(413, "内容太长")
        if not n:
            return {}
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            raise Error(415, "需要 JSON")
        try:
            data = json.loads(self.rfile.read(n).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise Error(400, "JSON 格式不正确")
        if not isinstance(data, dict):
            raise Error(400, "JSON 格式不正确")
        return data

    def same_origin(self):
        origin = self.headers.get("Origin")
        if not origin:
            return True
        return origin.rstrip("/") == f"http://{self.headers.get('Host', '')}"

    def need(self, role=None):
        who = self.who()
        if not who:
            raise Error(401, "请先选择身份")
        if role and who["role"] != role:
            raise Error(403, "这个功能只对" + ("店长" if role == "manager" else "伙伴本人") + "开放")
        return who

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def do_PUT(self):
        self.route("PUT")

    def do_DELETE(self):
        self.route("DELETE")

    def route(self, method):
        url = urlsplit(self.path)
        path = url.path
        qs = {k: v[-1] for k, v in parse_qs(url.query).items()}
        try:
            if method == "GET" and path in STATIC:
                name, kind = STATIC[path]
                return self.send(200, (WEB / name).read_bytes(), kind)
            if not path.startswith("/api/"):
                raise Error(404, "没有这个页面")
            if method != "GET" and not self.same_origin():
                raise Error(403, "来源不符")
            handler = ROUTES.get((method, path))
            if handler is None:
                for (m, prefix), fn in PREFIX_ROUTES.items():
                    if m == method and path.startswith(prefix):
                        return fn(self, path[len(prefix):], qs)
                raise Error(404, "没有这个接口")
            return handler(self, qs)
        except Error as e:
            self.send(e.status, {"error": e.message, **e.extra})
        except (ValueError, KeyError, TypeError) as e:
            self.send(400, {"error": "请求内容不正确"})
            print("请求错误：", type(e).__name__, file=sys.stderr)
        except Exception as e:  # noqa: BLE001
            print("服务器错误：", type(e).__name__, e, file=sys.stderr)
            self.send(500, {"error": "服务器出错了，请重试"})


# ================= 接口 =================
def r_state(h, qs):
    sv = APP.sv
    who = h.who()
    me = None
    if who:
        me = {"role": who["role"]}
        if who["role"] == "partner":
            p = sv.partner(who["pid"])
            me.update(pid=p["id"], name=p["name"], assist=p.get("assist", []))
        else:
            me.update(name="店长")
    cafe = sv.cafe
    views = sv.views()
    h.send(200, {
        "who": me,
        "cafe": {"name": cafe.name, "intro": cafe.raw["intro"], "open": cafe.raw["open"], "close": cafe.raw["close"],
                 "stations": [{k: s[k] for k in ("id", "name", "robot", "desc")} for s in cafe.stations]},
        "partners": [{"id": p["id"], "name": p["name"],
                      "stations": [cafe.station_name(st) for st in cafe.station_ids if st in p["stations"]]}
                     for p in views],
        "ai": APP.ai.status(),
        "demo": sv.demo_state(),
        "rules": payroll.rules_text(cafe),
        "days": list(DAY_NAMES),
    })


def r_session(h, qs):
    data = h.body()
    role = data.get("role")
    if role == "partner":
        p = APP.sv.partner(str(data.get("partner") or ""))
        who = {"role": "partner", "pid": p["id"]}
    elif role == "manager":
        who = {"role": "manager", "pid": None}
    else:
        raise Error(400, "身份不正确")
    sid = secrets.token_urlsafe(24)
    with APP.lock:
        APP.sessions[sid] = who
    h.send(200, {"ok": True}, headers={"Set-Cookie": f"wjsid={sid}; Path=/; HttpOnly; SameSite=Strict"})


def r_logout(h, qs):
    try:
        c = SimpleCookie(h.headers.get("Cookie", ""))
        sid = c.get("wjsid")
        if sid:
            APP.sessions.pop(sid.value, None)
    except CookieError:
        pass
    h.send(200, {"ok": True}, headers={"Set-Cookie": "wjsid=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict"})


def _pid(h, qs):
    who = h.need()
    if who["role"] == "manager":
        pid = qs.get("partner")
        if not pid:
            raise Error(400, "请指定伙伴")
        APP.sv.partner(pid)
        return pid, who
    return who["pid"], who


def profile(p, sv):
    done = sv.completed_map().get(p["id"], set())
    return {
        "id": p["id"], "name": p["name"], "assist": p.get("assist", []), "wage": p["wage"],
        "dailyMaxH": p["dailyMaxH"], "weeklyMaxH": p["weeklyMaxH"], "targetH": p["targetH"],
        "maxContMin": p["maxContMin"], "restMin": p["restMin"],
        "prefStations": [sv.cafe.station_name(s) for s in p.get("prefStations", [])],
        "prefTimes": [model.TIME_WORDS[t] for t in p.get("prefTimes", [])],
        "availability": p["availability"], "availabilityText": model.availability_text(p["availability"]),
        "stations": [sv.cafe.station_name(s) for s in sv.cafe.trained(done)],
        "coursesDone": len(done),
    }


def r_me(h, qs):
    who = h.need("partner")
    sv = APP.sv
    pid = who["pid"]
    p = sv.partner(pid)
    week = sv.this_week()
    st = sv.statement(pid, week)
    courses = sv.courses(pid)
    nxt = sv.next_shift(pid)
    h.send(200, {
        "profile": profile(p, sv),
        "today": {"date": clock.day_label(clock.now().date()), "shifts": sv.today_shifts(pid)},
        "next": nxt,
        "clock": sv.clock_state(pid), "paidBreak": sv.cafe.paid_break,
        "pay": st["totals"], "week": sv.week_label(week),
        "courses": {"done": sum(1 for c in courses if c["status"] == "done"), "total": len(courses),
                    "next": next((c for c in courses if c["status"] != "done"), None)},
    })


def r_clock(h, qs):
    who = h.need("partner")
    data = h.body()
    via = "voice" if data.get("via") == "voice" else "button"
    h.send(200, APP.sv.clock_action(who["pid"], data.get("action"), via))


def r_my_shifts(h, qs):
    pid, _ = _pid(h, qs)
    sv = APP.sv
    week = sv.week(qs.get("week"))
    h.send(200, {"week": sv.week_label(week), "shifts": sv.partner_shifts(pid, week)})


def r_explain(h, qs):
    who = h.need()
    sv = APP.sv
    week = sv.week(qs.get("week"))
    facts = sv.explain(week, qs.get("shift", ""), who["pid"] if who["role"] == "partner" else None)
    lines = facts["lines"]
    text, source = "".join(lines), rule_source(ai_reason())
    if APP.ai.active():
        try:
            purpose = "向伙伴本人说明为什么把这个班排给你" if who["role"] == "partner" else f"向店长说明为什么把这个班排给{facts['partnerName']}"
            text, m, ms = ai.phrase(APP.ai, purpose, lines)
            source = ai_source(m, ms)
        except ai.Unavailable as e:
            source = rule_source(str(e))
    h.send(200, {**facts, "text": text, "source": source})


def r_pay(h, qs):
    pid, who = _pid(h, qs)
    sv = APP.sv
    week = sv.week(qs.get("week"))
    st = sv.statement(pid, week)
    h.send(200, {**st, "week": sv.week_label(week), "rules": payroll.rules_text(sv.cafe)})


def r_pay_csv(h, qs):
    who = h.need()
    sv = APP.sv
    week = sv.week(qs.get("week"))
    if who["role"] == "manager" and qs.get("partner") in (None, "", "all"):
        sts = [sv.statement(p["id"], week) for p in sv.partners()]
        name = f"无界咖啡馆_全部伙伴结算_{week.isoformat()}.csv"
    else:
        pid, _ = _pid(h, qs)
        sts = [sv.statement(pid, week)]
        name = f"无界咖啡馆_{sts[0]['name']}_结算_{week.isoformat()}.csv"
    from urllib.parse import quote
    h.send(200, payroll.csv_text(sts).encode("utf-8"), "text/csv; charset=utf-8",
           {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


def r_courses(h, qs):
    pid, _ = _pid(h, qs)
    courses = APP.sv.courses(pid)
    wage = APP.sv.partner(pid)["wage"]
    for course in courses:
        course["payAmount"] = f"{payroll.amount_for(course['minutes'], wage):.2f}"
    h.send(200, {"courses": courses, "stations": [
        {"name": s["name"], "courses": [APP.sv.cafe.course_title(c) for c in s["courses"]]} for s in APP.sv.cafe.stations]})


def r_course_prefix(h, rest, qs):
    who = h.need("partner")
    parts = rest.strip("/").split("/")
    cid = parts[0]
    if h.command == "GET" and len(parts) == 1:
        return h.send(200, APP.sv.course_detail(who["pid"], cid))
    if h.command == "POST" and len(parts) == 2 and parts[1] == "start":
        return h.send(200, APP.sv.start_course(who["pid"], cid))
    if h.command == "POST" and len(parts) == 2 and parts[1] == "complete":
        data = h.body()
        return h.send(200, APP.sv.complete_course(who["pid"], cid, data.get("answers")))
    raise Error(404, "没有这个接口")


def r_avail_parse(h, qs):
    pid, who = _pid(h, qs)
    sv = APP.sv
    text = str(h.body().get("text") or "").strip()
    if not 2 <= len(text) <= 300:
        raise Error(400, "请用 2–300 个字说说你的可工作时段")
    result, source, reason = None, None, ai_reason()
    if APP.ai.active():
        try:
            parsed, m, ms = ai.parse_availability(APP.ai, text, DAY_NAMES[clock.now().weekday()])
            if parsed["days"]:
                result, source = parsed, ai_source(m, ms)
            else:
                reason = "AI 没有识别出时段"
        except ai.Unavailable as e:
            reason = str(e)
    if result is None:
        result = intents.parse_availability(text)
        result.setdefault("note", "")
        source = rule_source(reason)
    p = sv.partner(pid)
    days = {k: model.normalize_windows(v, sv.cafe) for k, v in result["days"].items() if k in DAY_KEYS}
    merged = {k: days.get(k, p["availability"].get(k, [])) for k in DAY_KEYS}
    h.send(200, {
        "days": days, "merged": merged, "mergedText": model.availability_text(merged),
        "changed": [k for k in DAY_KEYS if k in days and days[k] != p["availability"].get(k, [])],
        "unmentioned": [k for k in DAY_KEYS if k not in days],
        "unclear": result.get("unclear", []), "note": result.get("note", ""), "source": source,
    })


def r_avail_put(h, qs):
    pid, who = _pid(h, qs)
    data = h.body()
    if data.get("confirmed") is not True:
        raise Error(400, "需要本人确认后才能保存")
    if who["role"] == "manager" and data.get("consent") is not True:
        raise Error(400, "店长代为修改，需要先勾选“已征得本人同意”")
    p = APP.sv.update_availability(pid, data.get("availability"), data.get("limits"))
    h.send(200, {"ok": True, "profile": profile(p, APP.sv),
                 "message": "已保存可工作时段：" + model.availability_text(p["availability"]) + "。店长重新排班后生效。"})


def r_assist(h, qs):
    who = h.need("partner")
    p = APP.sv.update_assist(who["pid"], h.body().get("assist"))
    h.send(200, {"ok": True, "assist": p["assist"]})


def r_command(h, qs):
    who = h.need()
    text = str(h.body().get("text") or "").strip()
    if not 1 <= len(text) <= 120:
        raise Error(400, "指令为空或太长")
    role = who["role"]
    r = intents.parse_command(text, role)
    if r:
        return h.send(200, {**r, "text": text, "source": rule_source()})
    reason = ai_reason()
    if APP.ai.active():
        try:
            intent, m, ms = ai.classify(APP.ai, text, intents.allowed_intents(role))
            out = {"intent": intent, "label": intents.allowed_intents(role).get(intent, "没听懂"), "text": text,
                   "source": ai_source(m, ms)}
            if intent == "ask":
                out["question"] = text
            return h.send(200, out)
        except ai.Unavailable as e:
            reason = str(e)
    h.send(200, {"intent": "unknown", "label": "没听懂", "text": text, "source": rule_source(reason)})


# ---------- 店长 ----------
def r_schedule(h, qs):
    h.need("manager")
    h.send(200, APP.sv.report(APP.sv.week(qs.get("week"))))


def r_schedule_run(h, qs):
    h.need("manager")
    sv = APP.sv
    week = sv.week(h.body().get("week"))
    sv.rerun(week)
    h.send(200, sv.report(week))


def r_swap_options(h, qs):
    h.need("manager")
    sv = APP.sv
    h.send(200, {"options": sv.swap_options(sv.week(qs.get("week")), qs.get("shift", ""))})


def r_swap(h, qs):
    h.need("manager")
    sv = APP.sv
    data = h.body()
    week = sv.week(data.get("week"))
    result = sv.swap(week, str(data.get("shift")), str(data.get("partner")))
    if not result["ok"]:
        return h.send(200, result)
    name = sv.partner(str(data.get("partner")))["name"]
    h.send(200, {**result, "message": f"已换给{name}，8 项核验全部通过。"})


def r_assign(h, qs):
    h.need("manager")
    sv = APP.sv
    d = h.body()
    week = sv.week(d.get("week"))
    result = sv.assign(week, int(d["day"]), str(d["station"]), clock.parse_hm(d["start"]), clock.parse_hm(d["end"]), str(d["partner"]))
    if not result["ok"]:
        return h.send(200, result)
    name = sv.partner(str(d["partner"]))["name"]
    h.send(200, {**result, "message": f"已指派{name}，8 项核验全部通过。"})


def r_partners(h, qs):
    h.need("manager")
    sv = APP.sv
    week = sv.this_week()
    data = sv.schedule(week)
    loads = {}
    for sh in data["shifts"]:
        loads[sh["partner"]] = loads.get(sh["partner"], 0) + sh["end"] - sh["start"]
    out = []
    for p in sv.partners():
        row = profile(p, sv)
        row["weekHours"] = loads.get(p["id"], 0) / 60
        row["courses"] = [{"title": c["title"], "status": c["status"]} for c in sv.courses(p["id"])]
        out.append(row)
    h.send(200, {"partners": out})


def r_demand(h, qs):
    h.need("manager")
    sv = APP.sv
    if h.command == "PUT":
        rows = h.body().get("demand")
        if not isinstance(rows, list) or not 1 <= len(rows) <= 60:
            raise Error(400, "需求表格式不正确")
        clean = []
        for r in rows:
            st = str(r.get("station"))
            days = sorted({int(x) for x in r.get("days", [])})
            a, b = clock.parse_hm(r.get("start")), clock.parse_hm(r.get("end"))
            cnt = int(r.get("count"))
            if st not in sv.cafe.station_ids or not days or not all(0 <= x <= 6 for x in days):
                raise Error(400, "岗位或日期不正确")
            if not (sv.cafe.open <= a < b <= sv.cafe.close) or a % 30 or b % 30 or not 1 <= cnt <= 3:
                raise Error(400, "时间需在营业时间内、按半小时对齐，人数 1–3")
            clean.append({"station": st, "days": days, "start": clock.hm(a), "end": clock.hm(b), "count": cnt,
                          "label": str(r.get("label") or "")[:20]})
        sv.store.kv_set("demand", clean)
    h.send(200, {"demand": sv.demand(), "stations": [{"id": s["id"], "name": s["name"]} for s in sv.cafe.stations],
                 "open": sv.cafe.raw["open"], "close": sv.cafe.raw["close"]})


def r_team_pay(h, qs):
    h.need("manager")
    sv = APP.sv
    h.send(200, sv.team(sv.week(qs.get("week"))))


def r_pending(h, qs):
    h.need("manager")
    h.send(200, {"pending": APP.sv.pending()})


def r_pending_prefix(h, rest, qs):
    h.need("manager")
    parts = rest.strip("/").split("/")
    if len(parts) != 2 or parts[1] != "resolve":
        raise Error(404, "没有这个接口")
    data = h.body()
    h.send(200, APP.sv.resolve(int(parts[0]), str(data.get("end") or ""), str(data.get("note") or "")))


def r_ask(h, qs):
    h.need("manager")
    sv = APP.sv
    question = str(h.body().get("question") or "").strip()
    if not 2 <= len(question) <= 200:
        raise Error(400, "请输入 2–200 个字的问题")
    partners = sv.partners()
    today = clock.now().weekday()
    q, parse_src, reason = None, None, ai_reason()
    if APP.ai.active():
        try:
            q, m, ms = ai.parse_question(APP.ai, question, [p["name"] for p in partners], today)
            if q.get("partnerName"):
                q["partner"] = next(p["id"] for p in partners if p["name"] == q["partnerName"])
            parse_src = ai_source(m, ms)
        except ai.Unavailable as e:
            reason = str(e)
    rq = intents.parse_question(question, partners, today)
    if q is None or (q["type"] == "unknown" and rq["type"] != "unknown"):
        q, parse_src = rq, rule_source(reason)
    res = qa.answer(sv, q)
    text, ans_src = res["answer"], rule_source(reason)
    if res["facts"] and APP.ai.active():
        try:
            text, m, ms = ai.phrase(APP.ai, "回答店长的排班问题：" + question, [res["answer"]] + res["facts"])
            ans_src = ai_source(m, ms)
        except ai.Unavailable as e:
            ans_src = rule_source(str(e))
    readable = {
        "type": {"cover": "谁能顶班", "working": "谁在班", "gaps": "哪些班没排满", "training": "培训进度",
                 "hours": "本周工时", "pay": "本周收入", "unknown": "暂不支持"}[q["type"]],
        "days": [DAY_NAMES[d] for d in q.get("days", [])],
        "time": f"{clock.hm(q['start'])}–{clock.hm(q['end'])}" if q.get("start") is not None and q.get("end") is not None else None,
        "station": sv.cafe.station_name(q["station"]) if q.get("station") else None,
        "partner": sv.partner(q["partner"])["name"] if q.get("partner") else None,
    }
    h.send(200, {"question": question, "query": readable, "answer": text, "ruleAnswer": res["answer"],
                 "facts": res["facts"], "source": {"parse": parse_src, "answer": ans_src}})


def r_ai(h, qs):
    if h.command == "POST":
        h.need("manager")
        enabled = bool(h.body().get("enabled"))
        APP.ai.enabled = enabled
        APP.sv.store.kv_set("aiEnabled", enabled)
    h.send(200, APP.ai.status())


def r_demo_advance(h, qs):
    h.need()
    h.send(200, APP.sv.advance(int(h.body().get("minutes") or 0)))


def r_demo_clock_reset(h, qs):
    h.need()
    h.send(200, APP.sv.reset_clock())


def r_demo_reset(h, qs):
    h.need("manager")
    APP.sv.seed()
    h.send(200, {"ok": True, "message": "已恢复演示数据：20 位虚构伙伴、上周和本周的排班与计时记录。"})


ROUTES = {
    ("GET", "/api/state"): r_state,
    ("POST", "/api/session"): r_session,
    ("DELETE", "/api/session"): r_logout,
    ("GET", "/api/me"): r_me,
    ("POST", "/api/clock"): r_clock,
    ("GET", "/api/my/shifts"): r_my_shifts,
    ("GET", "/api/explain"): r_explain,
    ("GET", "/api/pay"): r_pay,
    ("GET", "/api/pay.csv"): r_pay_csv,
    ("GET", "/api/courses"): r_courses,
    ("POST", "/api/availability/parse"): r_avail_parse,
    ("PUT", "/api/availability"): r_avail_put,
    ("PUT", "/api/assist"): r_assist,
    ("POST", "/api/command"): r_command,
    ("GET", "/api/schedule"): r_schedule,
    ("POST", "/api/schedule/run"): r_schedule_run,
    ("GET", "/api/schedule/options"): r_swap_options,
    ("POST", "/api/schedule/swap"): r_swap,
    ("POST", "/api/schedule/assign"): r_assign,
    ("GET", "/api/partners"): r_partners,
    ("GET", "/api/demand"): r_demand,
    ("PUT", "/api/demand"): r_demand,
    ("GET", "/api/team-pay"): r_team_pay,
    ("GET", "/api/pending"): r_pending,
    ("POST", "/api/ask"): r_ask,
    ("GET", "/api/ai"): r_ai,
    ("POST", "/api/ai"): r_ai,
    ("POST", "/api/demo/advance"): r_demo_advance,
    ("POST", "/api/demo/clock-reset"): r_demo_clock_reset,
    ("POST", "/api/demo/reset"): r_demo_reset,
}
PREFIX_ROUTES = {
    ("GET", "/api/courses/"): r_course_prefix,
    ("POST", "/api/courses/"): r_course_prefix,
    ("POST", "/api/pending/"): r_pending_prefix,
}


def start_offset(start_at):
    """--start-at 13:55：让演示时钟从今天 13:55 开始（页面上会同时显示真实时间）。"""
    if not start_at:
        return None
    real = clock.real_now()
    target = clock.at(real.date(), clock.parse_hm(start_at))
    return int((target - real).total_seconds())


def make_app(data_dir, ai_enabled=True, ai_client=None, reset=False, start_at=None):
    global APP
    store = Store(Path(data_dir) / "cafe.sqlite3")
    sv = Service(store, offset=start_offset(start_at))
    if reset:
        sv.seed()
    client = ai_client or ai.Client(enabled=ai_enabled and store.kv_get("aiEnabled", True) is not False)
    if not ai_enabled:
        client.enabled = False
    APP = App(sv, client)
    return APP


def main(argv=None):
    ap = argparse.ArgumentParser(description="无界咖啡馆 · 远程上岗排班")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8834)
    ap.add_argument("--data", default=str(ROOT / "runtime"))
    ap.add_argument("--open", action="store_true")
    ap.add_argument("--no-ai", action="store_true")
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--start-at", metavar="HH:MM", help="演示时钟从今天这个时间开始，例如 13:55")
    args = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except (AttributeError, ValueError):
        pass
    url = f"http://127.0.0.1:{args.port}/"
    try:
        httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    except OSError:
        print(f"端口 {args.port} 已被占用。可能已经开着一个，直接打开 {url}")
        if args.open:
            webbrowser.open(url)
        return 1
    app = make_app(args.data, ai_enabled=not args.no_ai, reset=args.reset, start_at=args.start_at)
    st = app.ai.status()
    print("无界咖啡馆 · 远程上岗排班（全部为虚构演示数据）")
    print("打开：", url)
    if args.host not in ("127.0.0.1", "localhost"):
        print(f"注意：已在 {args.host} 上监听，同一网络的设备可以访问。演示结束请关闭。")
    print("AI：", f"已开启，主模型 {st['model']}，备用 {'、'.join(st['fallbacks'])}" if st["active"] else
          ("已关闭，全部由规则完成" if not st["enabled"] else "未配置密钥，全部由规则完成（运行「配置AI.cmd」）"))
    print("演示时钟：", app.sv.demo_state()["nowText"], "（北京时间）")
    print("关闭：按 Ctrl+C，或直接关掉这个窗口。")
    if args.open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
