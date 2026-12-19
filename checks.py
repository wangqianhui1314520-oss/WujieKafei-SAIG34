"""排班核验：和排班算法分开写的一套独立检查。

自动排班的结果、店长手动换班、从缺口直接指派，都要经过这里逐条核对。
"""
from clock import DAY_NAMES, hm
from model import SLOT

LABELS = {
    "hours": "在营业时间内",
    "avail": "在本人可工作时段内",
    "trained": "已完成这个岗位需要的培训",
    "length": "班次时长合规",
    "overlap": "同一时间没有别的班",
    "rest": "两个班之间留够本人需要的休息",
    "daily": "不超过本人每天上限",
    "weekly": "不超过本人每周上限",
}
ORDER = ("avail", "trained", "hours", "length", "overlap", "rest", "daily", "weekly")


def _item(key, ok, detail):
    return {"key": key, "ok": bool(ok), "label": LABELS[key], "detail": detail}


def check_shift(shift, pv, others, cafe):
    """shift: {day, station, start, end}（分钟）；pv: model.view()；others: 同一伙伴本周其它班次。"""
    d, s, a, b = shift["day"], shift["station"], shift["start"], shift["end"]
    day = DAY_NAMES[d]
    span = f"{hm(a)}–{hm(b)}"
    out = []

    windows = pv["avail"].get(d, [])
    inside = next(((x, y) for x, y in windows if x <= a and b <= y), None)
    if inside:
        out.append(_item("avail", True, f"本人{day}可工作 {hm(inside[0])}–{hm(inside[1])}，班次 {span} 在其中"))
    elif windows:
        text = "、".join(f"{hm(x)}–{hm(y)}" for x, y in windows)
        out.append(_item("avail", False, f"本人{day}只在 {text} 可工作，班次 {span} 超出"))
    else:
        out.append(_item("avail", False, f"本人{day}没有填写可工作时段"))

    missing = cafe.missing(pv["completed"], s)
    if missing:
        out.append(_item("trained", False, "还差培训：" + "、".join("「" + cafe.course_title(c) + "」" for c in missing)))
    else:
        out.append(_item("trained", True, f"已完成「{cafe.station_name(s)}」需要的 {len(cafe.station_by_id[s]['courses'])} 门培训"))

    ok = cafe.open <= a < b <= cafe.close and a % SLOT == 0 and b % SLOT == 0
    out.append(_item("hours", ok, f"营业时间 {hm(cafe.open)}–{hm(cafe.close)}"))

    length = b - a
    ok = cafe.min_shift <= length <= pv["maxCont"]
    out.append(_item("length", ok, f"{length // 60} 小时 {length % 60} 分；最短 {cafe.min_shift} 分钟，本人最长连续 {pv['maxCont']} 分钟"
                     if length % 60 else f"{length // 60} 小时；最短 {cafe.min_shift} 分钟，本人最长连续 {pv['maxCont']} 分钟"))

    same_day = [o for o in others if o["day"] == d]
    clash = [o for o in same_day if o["start"] < b and a < o["end"]]
    out.append(_item("overlap", not clash, "无冲突" if not clash else
                     "与 " + "、".join(f"{cafe.station_name(o['station'])} {hm(o['start'])}–{hm(o['end'])}" for o in clash) + " 重叠"))

    tight = [o for o in same_day if o not in clash and (a - o["end"] < pv["rest"] and o["end"] <= a or o["start"] - b < pv["rest"] and b <= o["start"])]
    out.append(_item("rest", not tight, f"本人需要至少 {pv['rest']} 分钟" if not tight else
                     f"与 {hm(tight[0]['start'])}–{hm(tight[0]['end'])} 的班间隔不足 {pv['rest']} 分钟"))

    day_total = length + sum(o["end"] - o["start"] for o in same_day)
    out.append(_item("daily", day_total <= pv["daily"], f"当天合计 {day_total / 60:g} 小时，上限 {pv['daily'] / 60:g} 小时"))

    week_total = length + sum(o["end"] - o["start"] for o in others)
    out.append(_item("weekly", week_total <= pv["weekly"], f"本周合计 {week_total / 60:g} 小时，上限 {pv['weekly'] / 60:g} 小时"))

    return sorted(out, key=lambda x: ORDER.index(x["key"]))


def coverage(shifts, need, cafe):
    have = {k: [0] * cafe.T for k in need}
    for sh in shifts:
        row = have[(sh["day"], sh["station"])]
        for t in range(cafe.idx(sh["start"]), cafe.idx(sh["end"])):
            if 0 <= t < cafe.T:
                row[t] += 1
    return have


def gap_segments(need, have, cafe):
    """把缺人的半小时合并成段：[{day, station, start, end, missing}]。"""
    gaps = []
    for d in range(7):
        for s in cafe.station_ids:
            n, h = need[(d, s)], have[(d, s)]
            t = 0
            while t < cafe.T:
                miss = n[t] - h[t]
                if miss <= 0:
                    t += 1
                    continue
                u = t
                while u < cafe.T and n[u] - h[u] == miss:
                    u += 1
                gaps.append({"day": d, "station": s, "start": cafe.slot_start(t), "end": cafe.slot_start(u), "missing": miss})
                t = u
    return gaps


def validate(shifts, views, cafe, need, cutoff=None):
    """整周核验报告。cutoff 为本周已过去的分钟数（d*1440+m），之前的缺口只记为“已过去”。"""
    by_id = {v["id"]: v for v in views}
    keys = {k: [0, 0] for k in ORDER}
    problems = []
    per_shift = {}
    for sh in shifts:
        pv = by_id.get(sh["partner"])
        if pv is None:
            problems.append({"shift": sh["id"], "key": "avail", "detail": "找不到这位伙伴"})
            continue
        others = [o for o in shifts if o["partner"] == sh["partner"] and o is not sh]
        result = check_shift(sh, pv, others, cafe)
        per_shift[sh["id"]] = all(x["ok"] for x in result)
        for item in result:
            keys[item["key"]][1] += 1
            if item["ok"]:
                keys[item["key"]][0] += 1
            else:
                problems.append({"shift": sh["id"], "key": item["key"], "detail": item["detail"]})

    have = coverage(shifts, need, cafe)
    total = sum(sum(row) for row in need.values())
    covered = sum(min(n, h) for k in need for n, h in zip(need[k], have[k]))
    over = sum(max(0, h - n) for k in need for n, h in zip(need[k], have[k]))
    gaps = gap_segments(need, have, cafe)
    for g in gaps:
        g["past"] = cutoff is not None and g["day"] * 1440 + g["end"] <= cutoff

    fairness = []
    for v in sorted(views, key=lambda x: x["id"]):
        mine = [sh for sh in shifts if sh["partner"] == v["id"]]
        mins = sum(sh["end"] - sh["start"] for sh in mine)
        fairness.append({
            "partner": v["id"], "name": v["name"], "minutes": mins, "shifts": len(mine),
            "target": v["target"], "weekly": v["weekly"],
            "ratio": round(mins / v["target"], 3) if v["target"] else None,
            "stations": sorted(v["stations"], key=cafe.station_ids.index),
        })
    ratios = [f["ratio"] for f in fairness if f["ratio"] is not None and f["stations"]]
    return {
        "checks": [{"key": k, "label": LABELS[k], "ok": keys[k][0], "total": keys[k][1]} for k in ORDER],
        "allValid": not problems,
        "problems": problems,
        "perShift": per_shift,
        "shiftCount": len(shifts),
        "coverage": {"needSlots": total, "coveredSlots": covered, "overSlots": over,
                     "rate": round(covered / total, 4) if total else 1.0,
                     "needHours": total * SLOT / 60, "coveredHours": covered * SLOT / 60},
        "gaps": gaps,
        "fairness": fairness,
        "fairRange": [min(ratios), max(ratios)] if ratios else None,
    }
