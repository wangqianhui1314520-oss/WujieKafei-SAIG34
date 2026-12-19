"""店长问答：问题先变成结构化查询，答案里的每一条事实都由程序从数据里算出来。"""
from datetime import timedelta

import clock
from clock import DAY_NAMES, hm, week_start

HELP = "我能回答：谁能顶班、谁在班、哪些班没排满、谁还没完成培训、某位伙伴本周排了多少小时、某位伙伴本周收入。"


def _span_text(q, cafe):
    a = q["start"] if q["start"] is not None else cafe.open
    b = q["end"] if q["end"] is not None else cafe.close
    return a, b


def answer(sv, q):
    t = q["type"]
    fn = {"cover": cover, "working": working, "gaps": gaps, "training": training, "hours": hours, "pay": pay}.get(t)
    if not fn:
        return {"type": "unknown", "answer": "这个问题我还答不了。" + HELP, "facts": []}
    return fn(sv, q)


def _today_index():
    return clock.now().weekday()


def cover(sv, q):
    cafe = sv.cafe
    week = sv.this_week()
    days = q["days"] or [_today_index()]
    a, b = _span_text(q, cafe)
    station = q["station"]
    data = sv.schedule(week)
    loads = {}
    for sh in data["shifts"]:
        loads[sh["partner"]] = loads.get(sh["partner"], 0) + sh["end"] - sh["start"]
    facts, people = [], []
    for d in days[:2]:
        label = f"{DAY_NAMES[d]} {hm(a)}–{hm(b)}" + (f"「{cafe.station_name(station)}」" if station else "")
        found = []
        for v in sv.views():
            stations = [station] if station else sorted(v["stations"], key=cafe.station_ids.index)
            if station and station not in v["stations"]:
                continue
            if not stations:
                continue
            overlap = [(max(x, a), min(y, b)) for x, y in v["avail"].get(d, []) if min(y, b) - max(x, a) >= 60]
            if not overlap:
                continue
            busy = [sh for sh in data["shifts"] if sh["partner"] == v["id"] and sh["day"] == d and sh["start"] < b and a < sh["end"]]
            left = (v["weekly"] - loads.get(v["id"], 0)) / 60
            if left < cafe.min_shift / 60:
                continue
            free = [(x, y) for x, y in overlap if not any(sh["start"] < y and x < sh["end"] for sh in busy)]
            if not free:
                continue
            x, y = max(free, key=lambda w: w[1] - w[0])
            full = x <= a and y >= b
            who = "、".join(cafe.station_name(s) for s in stations)
            facts.append(f"{v['name']}：{DAY_NAMES[d]} {hm(x)}–{hm(y)} 有空，可上{who}，本周已排 {loads.get(v['id'], 0) / 60:g} 小时，"
                         f"还能再排 {left:g} 小时" + ("" if not busy else f"；同一天另有 {hm(busy[0]['start'])}–{hm(busy[0]['end'])} 的班"))
            found.append((not full, -(y - x), v["id"], v["name"], x, y, full))
        found.sort()
        if found:
            names = "、".join(n + ("" if full else f"（{hm(x)}–{hm(y)}）") for _, _, _, n, x, y, full in found[:5])
            people.append(f"{label}能顶班的有 {len(found)} 位：{names}。")
        else:
            people.append(f"{label}没有符合条件的伙伴（要在本人时段内、已完成培训、没有别的班、本周还有余量）。")
    return {"type": "cover", "answer": "".join(people), "facts": facts}


def working(sv, q):
    cafe = sv.cafe
    week = sv.this_week()
    days = q["days"] or [_today_index()]
    a, b = _span_text(q, cafe)
    data = sv.schedule(week)
    names = {p["id"]: p["name"] for p in sv.partners()}
    out, facts = [], []
    for d in days[:2]:
        rows = [sh for sh in data["shifts"] if sh["day"] == d and sh["start"] < b and a < sh["end"]
                and (not q["station"] or sh["station"] == q["station"])]
        for sh in rows:
            facts.append(f"{DAY_NAMES[d]} {cafe.station_name(sh['station'])} {hm(sh['start'])}–{hm(sh['end'])}：{names[sh['partner']]}")
        who = sorted({names[sh["partner"]] for sh in rows})
        out.append(f"{DAY_NAMES[d]} {hm(a)}–{hm(b)} 在班的有 {len(who)} 位：{'、'.join(who)}。" if who else
                   f"{DAY_NAMES[d]} {hm(a)}–{hm(b)} 没有排班。")
    return {"type": "working", "answer": "".join(out), "facts": facts}


def gaps(sv, q):
    rep = sv.report(sv.this_week())["report"]
    rows = [g for g in rep["gaps"] if not g["past"] and (not q["days"] or g["day"] in q["days"])
            and (not q["station"] or g["station"] == q["station"])]
    facts = []
    for g in rows:
        sug = "；".join(f"{s['name']}（{s['text']}）" for s in g["suggestions"][:2]) or "暂时没有可顶班的人"
        facts.append(f"{g['dayName']} {g['stationName']} {g['startText']}–{g['endText']} 缺 {g['missing']} 人；可顶班：{sug}")
    if not rows:
        return {"type": "gaps", "answer": "本周接下来的班都排满了。", "facts": []}
    return {"type": "gaps", "answer": f"本周接下来还有 {len(rows)} 段没排满，详见下面的依据。", "facts": facts}


def training(sv, q):
    cafe = sv.cafe
    done = sv.completed_map()
    facts = []
    if q["station"]:
        need = cafe.station_by_id[q["station"]]["courses"]
        label = f"「{cafe.station_name(q['station'])}」需要的培训"
    else:
        need = [c["id"] for c in cafe.courses]
        label = "全部 5 门培训"
    for p in sv.partners():
        miss = [c for c in need if c not in done.get(p["id"], set())]
        if miss:
            facts.append(f"{p['name']}：还差 " + "、".join("「" + cafe.course_title(c) + "」" for c in miss))
    if not facts:
        return {"type": "training", "answer": f"所有伙伴都完成了{label}。", "facts": []}
    return {"type": "training", "answer": f"还有 {len(facts)} 位伙伴没完成{label}。", "facts": facts}


def _partner(sv, q):
    pid = q.get("partner")
    if not pid and q.get("partnerName"):
        pid = next((p["id"] for p in sv.partners() if p["name"] == q["partnerName"]), None)
    return sv.partner(pid) if pid else None


def hours(sv, q):
    p = _partner(sv, q)
    if not p:
        return {"type": "hours", "answer": "请说出伙伴的名字，例如「林小禾这周排了多少小时」。", "facts": []}
    week = sv.this_week()
    rows = sv.partner_shifts(p["id"], week)
    total = sum(r["hours"] for r in rows)
    facts = [f"{r['dayName']} {r['stationName']} {r['start']}–{r['end']}（{r['hours']:g} 小时）" for r in rows]
    facts.append(f"本人目标 {p['targetH']:g} 小时，每周上限 {p['weeklyMaxH']:g} 小时")
    return {"type": "hours", "answer": f"{p['name']}本周排了 {len(rows)} 个班，共 {total:g} 小时（目标 {p['targetH']:g}，上限 {p['weeklyMaxH']:g}）。",
            "facts": facts}


def pay(sv, q):
    p = _partner(sv, q)
    if not p:
        return {"type": "pay", "answer": "请说出伙伴的名字，例如「林小禾本周收入多少」。", "facts": []}
    st = sv.statement(p["id"], sv.this_week())
    t = st["totals"]
    facts = [f"{x['dateText']} {'培训' if x['kind'] == 'training' else '上岗'} {x['formula']}" for x in st["lines"] if x["counted"]]
    if t["pending"]:
        facts.append(f"另有 {t['pending']} 段缺下岗时间，待店长确认，未计入")
    return {"type": "pay", "answer": f"{p['name']}本周到现在已计入 {clock.duration_text(t['minutes'])}，合计 {t['amount']} 元。",
            "facts": facts}
