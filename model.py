"""店铺设定、岗位与伙伴的排班视图。纯函数，不读写数据库。"""
import json
from pathlib import Path

from clock import DAY_KEYS, DAY_NAMES, hm, parse_hm

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
SLOT = 30
ASSIST_OPTIONS = ("读屏", "大字", "语音", "键盘", "高对比")
TIME_WORDS = {"morning": "上午", "afternoon": "下午", "evening": "傍晚和晚上"}


def load_json(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


class Cafe:
    def __init__(self, raw=None, courses=None):
        raw = raw or load_json("cafe.json")
        self.raw = raw
        self.name = raw["name"]
        self.open = parse_hm(raw["open"])
        self.close = parse_hm(raw["close"])
        self.slot = SLOT
        self.T = (self.close - self.open) // SLOT
        self.stations = raw["stations"]
        self.station_ids = [s["id"] for s in self.stations]
        self.station_by_id = {s["id"]: s for s in self.stations}
        rules = raw["rules"]
        self.min_shift = int(rules["minShift"])
        self.paid_break = int(rules["paidBreak"])
        self.forgot_hours = int(rules["forgotHours"])
        self.courses = courses if courses is not None else load_json("courses.json")
        self.course_by_id = {c["id"]: c for c in self.courses}

    def station_name(self, sid):
        return self.station_by_id[sid]["name"]

    def course_title(self, cid):
        return self.course_by_id[cid]["title"]

    def idx(self, minute):
        return (minute - self.open) // SLOT

    def slot_start(self, t):
        return self.open + t * SLOT

    def trained(self, completed):
        done = set(completed)
        return [s["id"] for s in self.stations if set(s["courses"]) <= done]

    def missing(self, completed, sid):
        done = set(completed)
        return [c for c in self.station_by_id[sid]["courses"] if c not in done]

    def need(self, demand):
        """{(day, station): [每个半小时需要的人数]}"""
        table = {(d, s): [0] * self.T for d in range(7) for s in self.station_ids}
        for block in demand:
            a = max(0, self.idx(parse_hm(block["start"])))
            b = min(self.T, self.idx(parse_hm(block["end"])))
            for d in block["days"]:
                row = table[(int(d), block["station"])]
                for t in range(a, b):
                    row[t] += int(block["count"])
        return table


def normalize_windows(windows, cafe):
    """把 [["13:10","19:00"], ...] 规整到营业时间内、半小时对齐、合并重叠。起点向后取整、终点向前取整，不超出本人原话。"""
    spans = []
    for pair in windows or []:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError("时段格式应为 [开始, 结束]")
        a, b = parse_hm(pair[0]), parse_hm(pair[1])
        a = max(a, cafe.open)
        b = min(b, cafe.close)
        a = -(-a // SLOT) * SLOT
        b = b // SLOT * SLOT
        if b - a >= SLOT:
            spans.append([a, b])
    spans.sort()
    merged = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [[hm(a), hm(b)] for a, b in merged]


def normalize_availability(avail, cafe):
    if not isinstance(avail, dict):
        raise ValueError("可工作时段格式不正确")
    out = {}
    for key in DAY_KEYS:
        out[key] = normalize_windows(avail.get(key, []), cafe)
    return out


def availability_text(avail):
    parts = []
    for i, key in enumerate(DAY_KEYS):
        spans = avail.get(key) or []
        if spans:
            parts.append(DAY_NAMES[i] + " " + "、".join(f"{a}–{b}" for a, b in spans))
    return "；".join(parts) if parts else "暂未填写"


def view(partner, completed, cafe):
    """排班用的伙伴视图：时间全部换成分钟。"""
    avail = {}
    for i, key in enumerate(DAY_KEYS):
        avail[i] = [(parse_hm(a), parse_hm(b)) for a, b in partner["availability"].get(key, [])]
    done = set(completed)
    return {
        "id": partner["id"],
        "name": partner["name"],
        "avail": avail,
        "completed": done,
        "stations": set(cafe.trained(done)),
        "daily": int(round(float(partner["dailyMaxH"]) * 60)),
        "weekly": int(round(float(partner["weeklyMaxH"]) * 60)),
        "target": int(round(float(partner["targetH"]) * 60)),
        "maxCont": int(partner["maxContMin"]),
        "rest": int(partner["restMin"]),
        "prefStations": list(partner.get("prefStations") or []),
        "prefTimes": list(partner.get("prefTimes") or []),
    }


def time_bucket(minute):
    if minute < 12 * 60:
        return "morning"
    if minute < 17 * 60:
        return "afternoon"
    return "evening"


def validate_limits(data):
    """伙伴自己设定的上限，做基本范围检查。"""
    out = {}
    spec = {
        "dailyMaxH": (1, 10), "weeklyMaxH": (2, 40), "targetH": (0, 40),
        "maxContMin": (60, 360), "restMin": (0, 120),
    }
    for key, (lo, hi) in spec.items():
        if key not in data:
            continue
        val = float(data[key])
        if not lo <= val <= hi:
            raise ValueError(f"{key} 超出范围")
        if key in ("maxContMin", "restMin"):
            val = int(val) // 15 * 15
        elif key in ("dailyMaxH", "weeklyMaxH", "targetH"):
            val = round(val * 2) / 2
        out[key] = val
    if "maxContMin" in out:
        out["maxContMin"] = max(60, int(out["maxContMin"]) // SLOT * SLOT)
    return out
