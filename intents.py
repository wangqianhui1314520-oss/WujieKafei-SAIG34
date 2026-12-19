"""规则解析：语音/文字指令、口语的可工作时段、店长的问题。AI 不可用时由这里兜底。"""
import re

from clock import DAY_KEYS

CN = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
DAY_CHAR = {"一": 0, "1": 0, "二": 1, "2": 1, "三": 2, "3": 2, "四": 3, "4": 3, "五": 4, "5": 4, "六": 5, "6": 5,
            "日": 6, "天": 6, "七": 6, "7": 6}
FULLWIDTH = str.maketrans("０１２３４５６７８９：－～　，；。（）", "0123456789:-~ ,;.()")


def cn_int(text):
    if text is None or text == "":
        return None
    if text.isdigit():
        return int(text)
    if text == "十":
        return 10
    if text.startswith("十"):
        return 10 + CN.get(text[1:], 0)
    if "十" in text:
        a, _, b = text.partition("十")
        return CN.get(a, 0) * 10 + (CN.get(b, 0) if b else 0)
    return CN.get(text)


def normalize(text):
    text = (text or "").translate(FULLWIDTH)
    return re.sub(r"\s+", "", text)


# ---------------- 指令 ----------------
PARTNER_INTENTS = {
    "clock_in": "上岗", "break_start": "开始休息", "break_end": "结束休息", "clock_out": "下岗",
    "status": "现在的状态", "today_shift": "今天的班", "next_shift": "下一个班", "week_shifts": "本周排班",
    "week_pay": "本周收入", "open_home": "打开今天", "open_shifts": "打开排班", "open_training": "打开培训",
    "open_pay": "打开结算", "open_availability": "打开可工作时段", "open_settings": "打开辅助设置",
}
COMMON_INTENTS = {
    "font_up": "放大字体", "font_down": "缩小字体", "font_reset": "标准字号", "contrast_on": "打开高对比",
    "contrast_off": "关闭高对比", "motion_reduce": "减少动效", "read_page": "朗读本页", "stop_speaking": "停止朗读",
    "help": "帮助", "confirm": "确认", "cancel": "取消", "switch_role": "切换身份",
}
MANAGER_INTENTS = {
    "open_schedule": "打开排班表", "run_schedule": "重新排班", "open_team": "打开伙伴", "open_demand": "打开人手需求",
    "open_payroll": "打开结算", "open_ask": "打开问答", "ask": "提问",
}
CONFIRM_NEEDED = {"clock_in", "break_start", "break_end", "clock_out", "run_schedule"}

QUESTION = re.compile(r"几[点天次个回时]|什么时候|哪天|哪几天|多少|吗|么|？|\?|有没有|是不是|怎么样|哪个|谁")


def _has(text, words):
    return any(w in text for w in words)


def parse_command(text, role="partner"):
    """返回 {intent, label} 或 None。只认清单里的说法，认不出来再交给 AI。"""
    t = normalize(text)
    t = re.sub(r"^(请|麻烦|帮我|我要|我想|小咖|你好)+", "", t)
    t = t.rstrip("吧呀啊了。.!！")
    if not t:
        return None
    asking = bool(QUESTION.search(t))

    if t in ("确认", "确定", "是的", "是", "对", "好的", "好", "没错", "确认上岗", "确认下岗"):
        return _r("confirm", role)
    if t in ("取消", "不要", "不用了", "算了", "不", "不是", "否"):
        return _r("cancel", role)
    if _has(t, ("停止朗读", "别读", "不要读", "停止播放", "安静", "别念", "停止说话")):
        return _r("stop_speaking", role)
    if _has(t, ("朗读本页", "读一下这页", "读本页", "念一下", "读一下", "这页写了什么", "朗读页面", "读给我听")):
        return _r("read_page", role)
    if _has(t, ("帮助", "能说什么", "可以说什么", "怎么用", "指令清单", "说什么指令")):
        return _r("help", role)
    if _has(t, ("放大", "字大", "大一点", "大字", "字号大", "看不清")):
        return _r("font_up", role)
    if _has(t, ("缩小", "字小", "小一点", "字号小")):
        return _r("font_down", role)
    if _has(t, ("标准字号", "恢复字号", "默认字号")):
        return _r("font_reset", role)
    if "对比" in t:
        return _r("contrast_off" if _has(t, ("关", "取消", "恢复")) else "contrast_on", role)
    if _has(t, ("减少动效", "关闭动画", "不要动画")):
        return _r("motion_reduce", role)
    if _has(t, ("切换身份", "换个身份", "退出登录", "换人")):
        return _r("switch_role", role)

    if role == "manager":
        if _has(t, ("重新排班", "自动排班", "重排", "排一下班", "生成排班")):
            return _r("run_schedule", role)
        if _has(t, ("人手需求", "需求表", "改需求")):
            return _r("open_demand", role)
        if asking and _has(t, ("谁", "顶班", "有空", "缺口", "缺人", "多少", "几个", "培训", "工时", "收入")):
            return {"intent": "ask", "label": "提问", "question": text.strip()}
        if _has(t, ("排班表", "看排班", "打开排班", "排班")):
            return _r("open_schedule", role)
        if _has(t, ("伙伴", "团队", "名单")):
            return _r("open_team", role)
        if _has(t, ("结算", "工资", "待确认")):
            return _r("open_payroll", role)
        if _has(t, ("问答", "提问")):
            return _r("open_ask", role)
        return None

    # 伙伴：先认问题，再认动作，避免“我今天几点上班”被当成“上岗”
    if asking or _has(t, ("今天的班", "明天的班", "这周的班", "本周的班", "下一个班", "下个班", "本周收入", "这周收入")):
        if _has(t, ("收入", "工资", "挣", "赚", "多少钱", "结算")):
            return _r("week_pay", role)
        if _has(t, ("明天", "下一个班", "下个班", "下次")):
            return _r("next_shift", role)
        if _has(t, ("这周", "本周", "这星期", "这个星期", "几天")):
            return _r("week_shifts", role)
        if _has(t, ("今天", "几点上", "什么时候上")):
            return _r("today_shift", role)
        if _has(t, ("上岗了", "在岗", "状态", "休息了", "计时", "多久了", "多长时间")):
            return _r("status", role)
        if _has(t, ("班", "上岗", "上班")):
            return _r("today_shift", role)
    if _has(t, ("结束休息", "休息结束", "休息好", "我回来", "回来了", "继续工作", "继续上岗", "接着干")) or t == "回来":
        return _r("break_end", role)
    if _has(t, ("开始休息", "休息一下", "我要休息", "去休息", "歇一会", "歇会", "暂停一下", "小憩")) or t == "休息":
        return _r("break_start", role)
    if _has(t, ("下岗", "下班", "结束工作", "收工", "签退", "结束上岗")):
        return _r("clock_out", role)
    if _has(t, ("上岗", "开始工作", "上班", "开工", "签到", "开始上班")):
        return _r("clock_in", role)
    if _has(t, ("状态", "计时")):
        return _r("status", role)
    if _has(t, ("收入", "工资", "挣了", "赚了")):
        return _r("week_pay", role)
    if _has(t, ("结算单", "工资单", "明细")):
        return _r("open_pay", role)
    if _has(t, ("培训", "课程", "学习", "上课")):
        return _r("open_training", role)
    if _has(t, ("可工作时段", "时段", "空闲时间", "有空的时间", "改时间")):
        return _r("open_availability", role)
    if _has(t, ("辅助设置", "设置")):
        return _r("open_settings", role)
    if _has(t, ("排班", "我的班")):
        return _r("open_shifts", role)
    if _has(t, ("首页", "主页", "今天页", "回到今天")):
        return _r("open_home", role)
    return None


def allowed_intents(role):
    base = dict(COMMON_INTENTS)
    base.update(MANAGER_INTENTS if role == "manager" else PARTNER_INTENTS)
    return base


def _r(intent, role):
    return {"intent": intent, "label": allowed_intents(role).get(intent, intent)}


# ---------------- 口语时段 ----------------
PERIODS = {
    "早上": (9 * 60, 11 * 60), "早晨": (9 * 60, 11 * 60), "上午": (9 * 60, 12 * 60), "中午": (11 * 60, 14 * 60),
    "下午": (13 * 60, 18 * 60), "傍晚": (17 * 60, 19 * 60), "晚上": (18 * 60, 21 * 60), "夜里": (18 * 60, 21 * 60),
}
PER = r"(?P<{p}per>早上|早晨|上午|中午|下午|傍晚|晚上|夜里)?"
NUM = r"(?P<{p}h>\d{{1,2}}|[零一二两三四五六七八九十]{{1,3}})"
TAIL = r"(?:[:：](?P<{p}m>\d{{2}})|点(?:钟)?(?P<{p}half>半|一刻|三刻)?(?:(?P<{p}mm>\d{{1,2}}|[零一二三四五六七八九十]{{1,3}})分?)?)"


def _tp(prefix):
    return (PER + NUM + TAIL).format(p=prefix)


RANGE_RE = re.compile(_tp("a") + r"(?:到|至|-|~|—|–|一直到)" + _tp("b"))
SINGLE_RE = re.compile(_tp("c") + r"(?P<cdir>以后|之后|后|起|开始|以前|之前|前)")


def _hour(per, h, m):
    h = cn_int(h)
    if h is None:
        return None
    if per in ("下午", "傍晚", "晚上", "夜里") and h < 12:
        h += 12
    elif per == "中午" and h <= 3:
        h += 12
    elif not per and 1 <= h <= 8:
        h += 12  # 店 09:00 开门，“2 点到 6 点”按下午理解
    return h * 60 + m


def _minute(g, p):
    if g[p + "m"]:
        return int(g[p + "m"])
    half = g[p + "half"]
    if half == "半":
        return 30
    if half == "一刻":
        return 15
    if half == "三刻":
        return 45
    if g[p + "mm"]:
        return cn_int(g[p + "mm"]) or 0
    return 0


def parse_times(clause, open_m=9 * 60, close_m=21 * 60):
    spans = []
    for m in RANGE_RE.finditer(clause):
        g = m.groupdict()
        pa = g["aper"]
        pb = g["bper"] or pa
        a = _hour(pa, g["ah"], _minute(g, "a"))
        b = _hour(pb, g["bh"], _minute(g, "b"))
        if a is None or b is None:
            continue
        if b <= a and b + 12 * 60 <= 24 * 60 and b + 12 * 60 > a:
            b += 12 * 60
        if b > a:
            spans.append((a, b))
    if not spans:
        for m in SINGLE_RE.finditer(clause):
            g = m.groupdict()
            t = _hour(g["cper"], g["ch"], _minute(g, "c"))
            if t is None:
                continue
            if g["cdir"] in ("以后", "之后", "后", "起", "开始"):
                spans.append((t, close_m))
            else:
                spans.append((open_m, t))
    if not spans:
        if re.search(r"全天|一整天|整天|全日|都可以|随时", clause):
            spans.append((open_m, close_m))
        else:
            for word, span in PERIODS.items():
                if word in clause:
                    spans.append(span)
    out = []
    for a, b in spans:
        a, b = max(a, open_m), min(b, close_m)
        if b > a:
            out.append((a, b))
    return out


DAY_RANGE_RE = re.compile(r"(?:周|星期|礼拜)([一二三四五六日天1-7])(?:到|至|-|~|—|–)(?:周|星期|礼拜)?([一二三四五六日天1-7])")
DAY_RE = re.compile(r"(?:周|星期|礼拜)([一二三四五六日天1-7])")


def parse_days(clause):
    days = []
    for m in DAY_RANGE_RE.finditer(clause):
        a, b = DAY_CHAR[m.group(1)], DAY_CHAR[m.group(2)]
        if a <= b:
            days.extend(range(a, b + 1))
        else:
            days.extend(list(range(a, 7)) + list(range(0, b + 1)))
    rest = DAY_RANGE_RE.sub("", clause)
    for m in DAY_RE.finditer(rest):
        days.append(DAY_CHAR[m.group(1)])
    if re.search(r"工作日|平日", clause):
        days.extend(range(0, 5))
    if "周末" in clause or "双休" in clause:
        days.extend([5, 6])
    if re.search(r"每天|天天|每日|整周|一周七天|全周", clause):
        days.extend(range(7))
    if "今天" in clause or "明天" in clause:
        pass
    seen = []
    for d in days:
        if d not in seen:
            seen.append(d)
    excluded = []
    for m in re.finditer(r"除了?((?:(?:周|星期|礼拜)[一二三四五六日天1-7][、和及,]?)+)", clause):
        excluded.extend(DAY_CHAR[c] for c in re.findall(r"(?:周|星期|礼拜)([一二三四五六日天1-7])", m.group(1)))
    return [d for d in seen if d not in excluded]


NEG_RE = re.compile(r"不行|没空|没有空|不可以|不能|没时间|不来|不上|休息|有事|不方便")


def parse_availability(text, open_m=9 * 60, close_m=21 * 60):
    """口语 → {"days": {"mon": [[a,b]], ...}, "unclear": [...]}；只写入提到的天，没提到的天保持原样。"""
    t = normalize(text)
    clauses = [c for c in re.split(r"[,，;；.。!！\n]|但是|不过|另外|还有", t) if c]
    result = {}
    unclear = []
    last_days = []
    excluded = set()
    for m in re.finditer(r"除了?((?:(?:周|星期|礼拜)[一二三四五六日天1-7][、和及,，]?)+)", t):
        excluded.update(DAY_CHAR[c] for c in re.findall(r"(?:周|星期|礼拜)([一二三四五六日天1-7])", m.group(1)))
    for clause in clauses:
        if excluded and re.match(r"除了?(?:(?:周|星期|礼拜)[一二三四五六日天1-7][、和及]?)+(?:以外|之外|外)?$", clause):
            continue
        days = parse_days(clause)
        if excluded:
            named = {DAY_CHAR[c] for c in re.findall(r"(?:周|星期|礼拜)([一二三四五六日天1-7])", DAY_RANGE_RE.sub("", clause))}
            days = [d for d in days if d not in excluded or d in named]
        others = re.search(r"其他|其余|别的|剩下", clause)
        if others and not days:
            days = [d for d in range(7) if DAY_KEYS[d] not in result]
        if not days:
            days = last_days
        if not days:
            if parse_times(clause, open_m, close_m) or NEG_RE.search(clause):
                unclear.append(clause)
            continue
        negative = NEG_RE.search(clause) and not re.search(r"可以|能来|有空(?!.*不)", clause.replace("没有空", ""))
        spans = parse_times(clause, open_m, close_m)
        if negative and not spans:
            for d in days:
                result[DAY_KEYS[d]] = []
        elif spans:
            for d in days:
                cur = result.setdefault(DAY_KEYS[d], [])
                for a, b in spans:
                    cur.append([f"{a // 60:02d}:{a % 60:02d}", f"{b // 60:02d}:{b % 60:02d}"])
        else:
            unclear.append(clause)
        last_days = days
    return {"days": result, "unclear": unclear}


# ---------------- 店长问题 ----------------
STATION_WORDS = {
    "barista": ("吧台", "机械臂", "咖啡", "出杯"),
    "deliver": ("送餐", "送菜", "送饭"),
    "greet": ("迎宾", "点单", "门口", "前台", "接待"),
}


def parse_question(text, partners, today_index):
    t = normalize(text)
    q = {"type": "unknown", "days": [], "start": None, "end": None, "station": None, "partner": None}
    if "今天" in t:
        q["days"] = [today_index]
    elif "明天" in t:
        q["days"] = [(today_index + 1) % 7]
    elif "后天" in t:
        q["days"] = [(today_index + 2) % 7]
    else:
        q["days"] = parse_days(t)
    spans = parse_times(t)
    if spans:
        q["start"], q["end"] = min(a for a, _ in spans), max(b for _, b in spans)
    for sid, words in STATION_WORDS.items():
        if _has(t, words):
            q["station"] = sid
            break
    for p in partners:
        name = p["name"]
        if name in t or (len(name) == 3 and name[1:] in t):
            q["partner"] = p["id"]
            break
    if _has(t, ("顶班", "顶一下", "替班", "代班", "有空", "能来", "能上", "可以上", "谁可以", "谁能", "补位", "补班")):
        q["type"] = "cover"
    elif _has(t, ("谁在班", "谁上班", "谁值班", "排了谁", "谁当班", "谁在岗", "哪些人上班", "谁的班")):
        q["type"] = "working"
    elif _has(t, ("缺口", "缺人", "没排满", "空缺", "排不满", "没人")):
        q["type"] = "gaps"
    elif _has(t, ("培训", "课程", "没学完", "没完成")):
        q["type"] = "training"
    elif _has(t, ("收入", "工资", "结算", "挣", "多少钱")):
        q["type"] = "pay"
    elif _has(t, ("多少小时", "工时", "排了几", "几个小时", "多少个小时", "排了多少")):
        q["type"] = "hours"
    elif q["partner"]:
        q["type"] = "hours"
    elif "谁" in t:
        q["type"] = "cover" if (q["days"] or spans) else "working"
    return q
