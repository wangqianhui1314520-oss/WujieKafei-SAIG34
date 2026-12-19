"""一周自动排班：确定性贪心，可解释。

硬约束（任何一条不满足都不会排）：
  在本人可工作时段内；已完成该岗位培训；同一时间只有一个班；
  单个班不短于最短班长、不超过本人最长连续时长；同一天两个班之间留够本人需要的休息；
  不超过本人每天、每周上限。
软目标（按顺序比较）：
  ① 不多排人（不超出需求）；② 本周已排工时占目标比例低的伙伴优先（每 25% 一档）；
  ③ 一次覆盖更长的缺口（少换人、少碎片）；④ 照顾本人偏好的岗位和时段；⑤ 能顺延已有班次的优先；⑥ 编号。
先排最难排的（可用人手 / 需求 最低的那一天那个岗位），再排容易的。同样的输入永远得到同样的结果。
"""
import copy

from clock import DAY_NAMES, hm
from model import SLOT, TIME_WORDS, time_bucket

FACTORS = ("over", "fair", "cover", "overstaff", "pref", "extend", "id")


class Planner:
    def __init__(self, views, cafe, need, locked=(), cutoff=None, buckets=4, lookahead=2):
        self.buckets = buckets
        self.lookahead = lookahead
        self.views = sorted(views, key=lambda v: v["id"])
        self.by_id = {v["id"]: v for v in self.views}
        self.cafe = cafe
        self.need = need
        self.T = cafe.T
        self.have = {k: [0] * self.T for k in need}
        self.blocked = {k: [0] * self.T for k in need}
        self.shifts = []
        self.by = {v["id"]: [] for v in self.views}
        self.load = {v["id"]: 0 for v in self.views}
        self.dayload = {v["id"]: [0] * 7 for v in self.views}
        self.cutoff = cutoff
        self.seq = 0
        for sh in locked:
            if sh["partner"] in self.by_id:
                self._add(dict(sh), keep_id=True)

    # ---- 状态 ----
    def _add(self, sh, keep_id=False):
        row = self.have[(sh["day"], sh["station"])]
        for t in range(self.cafe.idx(sh["start"]), self.cafe.idx(sh["end"])):
            row[t] += 1
        pid = sh["partner"]
        self.by[pid].append(sh)
        self.load[pid] += sh["end"] - sh["start"]
        self.dayload[pid][sh["day"]] += sh["end"] - sh["start"]
        if not keep_id:
            self.seq += 1
        self.shifts.append(sh)
        return sh

    def _extend(self, sh, new_end):
        row = self.have[(sh["day"], sh["station"])]
        for t in range(self.cafe.idx(sh["end"]), self.cafe.idx(new_end)):
            row[t] += 1
        extra = new_end - sh["end"]
        self.load[sh["partner"]] += extra
        self.dayload[sh["partner"]][sh["day"]] += extra
        sh["end"] = new_end
        sh["why"]["extended"] = True

    def free(self, pid, d, start, end, exclude=None):
        rest = self.by_id[pid]["rest"]
        for sh in self.by[pid]:
            if sh is exclude or sh["day"] != d:
                continue
            if not (end + rest <= sh["start"] or sh["end"] + rest <= start):
                return False
        return True

    def bucket(self, pid):
        v = self.by_id[pid]
        ratio = self.load[pid] / v["target"] if v["target"] else 1.0
        return min(self.buckets, int(ratio * self.buckets))

    def first_open(self, d):
        """该天最早允许排新班的分钟（本周重排时，已开始的时间不再排）。"""
        if self.cutoff is None:
            return self.cafe.open
        rel = self.cutoff - d * 1440
        if rel <= self.cafe.open:
            return self.cafe.open
        if rel >= self.cafe.close:
            return None
        return -(-rel // SLOT) * SLOT

    # ---- 候选 ----
    def options(self, v, d, s, t, ignore_caps=False, ignore_training=False, slack=0):
        if not ignore_training and s not in v["stations"]:
            return []
        lo_day = self.first_open(d)
        if lo_day is None:
            return []
        ts = self.cafe.slot_start(t)
        te = ts + SLOT
        if ts < lo_day:
            return []
        window = None
        for a, b in v["avail"].get(d, []):
            if a - slack <= ts and te <= b + slack:
                window = (a - slack, b + slack)
                break
        if window is None:
            return []
        lo = max(window[0], self.cafe.open, lo_day)
        hi = min(window[1], self.cafe.close)
        pid = v["id"]
        day_left = v["daily"] - self.dayload[pid][d]
        week_left = v["weekly"] - self.load[pid]
        out = []
        # A) 顺延同岗位、正好在这里结束的班
        for sh in self.by[pid]:
            if sh["day"] == d and sh["station"] == s and sh["end"] == ts and not sh.get("locked"):
                for e in range(te, hi + 1, SLOT):
                    extra = e - ts
                    if e - sh["start"] > v["maxCont"]:
                        break
                    if not ignore_caps and (extra > day_left or extra > week_left):
                        break
                    if not self.free(pid, d, sh["start"], e, exclude=sh):
                        break
                    out.append({"start": ts, "end": e, "ext": sh})
        # B) 新开一个覆盖这个半小时的班
        maxlen = v["maxCont"] if ignore_caps else min(v["maxCont"], day_left, week_left)
        minlen = self.cafe.min_shift
        if maxlen >= minlen:
            first = max(lo, ts - maxlen + SLOT)
            first = -(-first // SLOT) * SLOT
            for start in range(first, ts + 1, SLOT):
                for end in range(max(start + minlen, te), min(hi, start + maxlen) + 1, SLOT):
                    if self.free(pid, d, start, end):
                        out.append({"start": start, "end": end, "ext": None})
        return out

    def score(self, v, d, s, opt):
        row_n, row_h = self.need[(d, s)], self.have[(d, s)]
        a, b = self.cafe.idx(opt["start"]), self.cafe.idx(opt["end"])
        new = sum(1 for u in range(a, b) if row_h[u] < row_n[u])
        over = (b - a) - new
        pref = (s in v["prefStations"]) + (time_bucket(opt["start"]) in v["prefTimes"])
        key = (over > 0, self.bucket(v["id"]), -new, over, -pref, 0 if opt["ext"] else 1, v["id"])
        return key, new, over, pref

    def best_for(self, v, d, s, t):
        best = None
        for opt in self.options(v, d, s, t):
            key, new, over, pref = self.score(v, d, s, opt)
            if new == 0:
                continue
            if best is None or key < best[0]:
                best = (key, opt, new, over, pref)
        return best

    # ---- 主流程 ----
    def order(self):
        pairs = []
        for (d, s), row in self.need.items():
            total = sum(row)
            if not total:
                continue
            supply = 0
            for v in self.views:
                if s not in v["stations"]:
                    continue
                for a, b in v["avail"].get(d, []):
                    supply += max(0, min(b, self.cafe.close) - max(a, self.cafe.open)) // SLOT
            pairs.append((supply / total, d, self.cafe.station_ids.index(s), s))
        pairs.sort()
        return [(d, s) for _, d, _, s in pairs]

    # ---- 状态快照（局部回溯用）----
    def _snapshot(self):
        return copy.deepcopy((self.have, self.blocked, self.by, self.load, self.dayload, self.shifts, self.seq))

    def _restore(self, snap):
        (self.have, self.blocked, self.by, self.load, self.dayload, self.shifts, self.seq) = copy.deepcopy(snap)

    def _missing(self, d, s):
        n, h = self.need[(d, s)], self.have[(d, s)]
        lo_day = self.first_open(d)
        return sum(max(0, n[t] - h[t]) for t in range(self.T)
                   if lo_day is not None and self.cafe.slot_start(t) >= lo_day)

    def _rank(self, d, s, t):
        ranked = []
        for v in self.views:
            got = self.best_for(v, d, s, t)
            if got:
                ranked.append((got[0], v, got))
        ranked.sort(key=lambda x: x[0])
        return ranked

    def _commit(self, d, s, t, ranked, idx):
        key, v, (_, opt, new, over, pref) = ranked[idx]
        decided = "only"
        if len(ranked) > 1:
            other = ranked[1][0] if idx == 0 else ranked[0][0]
            decided = next((FACTORS[i] for i in range(len(key)) if key[i] != other[i]), "id")
            if idx:
                decided = "lookahead"
        why = {
            "decided": decided, "rivals": len(ranked) - 1,
            "loadBefore": self.load[v["id"]], "target": v["target"],
            "needAt": self.need[(d, s)][t], "pref": pref, "auto": True,
        }
        if opt["ext"] is not None:
            self._extend(opt["ext"], opt["end"])
        else:
            self._add({"partner": v["id"], "day": d, "station": s,
                       "start": opt["start"], "end": opt["end"], "why": why})

    def _greedy(self, d, s, force=None):
        """从当前状态继续排 (d, s)。force：第一步改用排名第几的候选（局部回溯）。返回每一步的决策点。"""
        n, = (self.need[(d, s)],)
        decisions = []
        while True:
            h, blk = self.have[(d, s)], self.blocked[(d, s)]
            t = next((u for u in range(self.T) if h[u] + blk[u] < n[u]), None)
            if t is None:
                break
            ranked = self._rank(d, s, t)
            if not ranked:
                blk[t] += 1
                continue
            idx = 0
            if force is not None and not decisions:
                idx = min(force, len(ranked) - 1)
            decisions.append({"snap": self._snapshot() if len(ranked) > 1 else None, "n": len(ranked), "idx": idx})
            self._commit(d, s, t, ranked, idx)
        return decisions

    def _pass(self, d, s):
        n, blk = self.need[(d, s)], self.blocked[(d, s)]
        lo_day = self.first_open(d)
        for t in range(self.T):
            if lo_day is None or self.cafe.slot_start(t) < lo_day:
                blk[t] = n[t]
        decisions = self._greedy(d, s)
        best = (self._missing(d, s), None)
        if not best[0] or self.lookahead <= 0:
            return
        best_state = self._snapshot()
        for _ in range(2):
            improved = False
            for i, dec in enumerate(decisions):
                if dec["snap"] is None:
                    continue
                for alt in range(1, min(self.lookahead + 1, dec["n"])):
                    if alt == dec["idx"]:
                        continue
                    self._restore(dec["snap"])
                    tail = self._greedy(d, s, force=alt)
                    miss = self._missing(d, s)
                    if miss < best[0]:
                        best = (miss, None)
                        best_state = self._snapshot()
                        decisions = decisions[:i] + tail
                        improved = True
                        break
                if improved or not best[0]:
                    break
            if not improved or not best[0]:
                break
        self._restore(best_state)

    def objective(self):
        miss = sum(max(0, n - h) for k in self.need for n, h in zip(self.need[k], self.have[k]))
        over = sum(max(0, h - n) for k in self.need for n, h in zip(self.need[k], self.have[k]))
        ratios = [self.load[v["id"]] / v["target"] for v in self.views if v["target"] and v["stations"]]
        spread = round(max(ratios) - min(ratios), 3) if ratios else 0
        return (miss, over, spread, len(self.shifts))

    def run(self):
        for d, s in self.order():
            self._pass(d, s)
        return self.result()

    def result(self):
        fresh = [sh for sh in self.shifts if not sh.get("locked")]
        used = {sh["id"] for sh in self.shifts if sh.get("id")}
        n = 0
        for sh in sorted(fresh, key=lambda x: (x["day"], x["start"], self.cafe.station_ids.index(x["station"]), x["partner"])):
            if sh.get("id") in used and sh.get("locked"):
                continue
            while True:
                n += 1
                cand = f"s{n:03d}"
                if cand not in used:
                    break
            sh["id"] = cand
            used.add(cand)
        return sorted(self.shifts, key=lambda x: (x["day"], x["start"], self.cafe.station_ids.index(x["station"]), x["partner"]))


STRATEGIES = (4, 8, 2)  # 公平分档：每 25%、12.5%、50% 一档


def plan_week(views, cafe, need, locked=(), cutoff=None):
    """用三种公平分档各排一次（每次都带局部回溯），取缺口最少、多排最少、工时最均衡的一份。结果完全确定。"""
    best = None
    for buckets in STRATEGIES:
        pl = Planner(views, cafe, need, locked=locked, cutoff=cutoff, buckets=buckets)
        shifts = pl.run()
        score = pl.objective()
        if best is None or score < best[0]:
            best = (score, shifts)
    return best[1]


# ---- 缺口的可顶班人选 ----
def suggestions(gap, views, shifts, cafe, need, limit=4):
    pl = Planner(views, cafe, need, locked=[dict(sh, locked=True) for sh in shifts])
    d, s = gap["day"], gap["station"]
    t = cafe.idx(gap["start"])
    out = []
    for v in pl.views:
        busy = [sh for sh in pl.by[v["id"]] if sh["day"] == d and sh["start"] < gap["end"] and gap["start"] < sh["end"]]
        if busy:
            sh = busy[0]
            if s in v["stations"] and sh["station"] != s:
                covers = max(0, min(sh["end"], gap["end"]) - max(sh["start"], gap["start"]))
                out.append({"tier": "busy", "partner": v["id"], "name": v["name"], "start": max(sh["start"], gap["start"]),
                            "end": min(sh["end"], gap["end"]), "covers": covers,
                            "text": f"此时在「{cafe.station_name(sh['station'])}」{hm(sh['start'])}–{hm(sh['end'])} 的班，可以调过来，那个班要另找人"})
            continue
        tier = None
        opts = pl.options(v, d, s, t)
        if opts:
            tier = "direct"
        elif s not in v["stations"] and pl.options(v, d, s, t, ignore_training=True):
            tier = "training"
            opts = pl.options(v, d, s, t, ignore_training=True)
        elif s in v["stations"] and pl.options(v, d, s, t, ignore_caps=True):
            tier = "caps"
            opts = pl.options(v, d, s, t, ignore_caps=True)
        elif s in v["stations"] and pl.options(v, d, s, t, slack=60):
            tier = "near"
            opts = pl.options(v, d, s, t, slack=60)
        if not tier:
            continue
        opts = [o for o in opts if o["ext"] is None] or opts
        best = None
        for o in opts:
            key, new, over, _ = pl.score(v, d, s, o)
            k2 = (-min(new, (gap["end"] - gap["start"]) // SLOT), over, o["start"])
            if best is None or k2 < best[0]:
                best = (k2, o)
        o = best[1]
        out.append(_suggestion(tier, v, d, s, o, pl, cafe, gap))
    rank = {"direct": 0, "training": 1, "caps": 2, "near": 3, "busy": 4}
    out.sort(key=lambda x: (rank[x["tier"]], -x["covers"], x["partner"]))
    return out[:limit]


def _suggestion(tier, v, d, s, o, pl, cafe, gap):
    start, end = o["start"], o["end"]
    covers = max(0, min(end, gap["end"]) - max(start, gap["start"]))
    pid = v["id"]
    if tier == "direct":
        text = f"可以直接指派 {hm(start)}–{hm(end)}"
    elif tier == "training":
        miss = cafe.missing(v["completed"], s)
        text = "完成" + "、".join("「" + cafe.course_title(c) + "」" for c in miss) + "培训后可排"
    elif tier == "caps":
        wk = (pl.load[pid] + (end - start)) / 60
        if pl.load[pid] + (end - start) > v["weekly"]:
            text = f"本周已排 {pl.load[pid] / 60:g} 小时，再排会到 {wk:g} 小时，超过本人上限 {v['weekly'] / 60:g} 小时，需本人同意加时"
        else:
            text = f"当天已排 {pl.dayload[pid][d] / 60:g} 小时，再排会超过本人每天上限 {v['daily'] / 60:g} 小时，需本人同意"
    else:
        spans = "、".join(f"{hm(a)}–{hm(b)}" for a, b in v["avail"].get(d, []))
        text = f"本人{DAY_NAMES[d]}可工作 {spans}，和这段只差不到 1 小时，可以问问本人"
    return {"tier": tier, "partner": pid, "name": v["name"], "start": start, "end": end,
            "covers": covers, "text": text}


# ---- 为什么排我这个班 ----
def explain_facts(shift, pv, cafe, need, week_shifts):
    d, s, a, b = shift["day"], shift["station"], shift["start"], shift["end"]
    why = shift.get("why") or {}
    window = next(((x, y) for x, y in pv["avail"].get(d, []) if x <= a and b <= y), None)
    lines = []
    if window:
        lines.append(f"你填的{DAY_NAMES[d]}可工作时段是 {hm(window[0])}–{hm(window[1])}，这个班 {hm(a)}–{hm(b)} 在其中。")
    courses = cafe.station_by_id[s]["courses"]
    lines.append(f"你已完成「{cafe.station_name(s)}」需要的" + "、".join("「" + cafe.course_title(c) + "」" for c in courses) + "。")
    row = need[(d, s)][cafe.idx(a):cafe.idx(b)]
    if row:
        lo, hi = min(row), max(row)
        cnt = f"{hi} 人" if lo == hi else f"{lo}–{hi} 人"
        lines.append(f"{DAY_NAMES[d]} {hm(a)}–{hm(b)}「{cafe.station_name(s)}」需要 {cnt}。")
    decided = why.get("decided")
    if why.get("manual"):
        lines.append("这个班是店长手动调整的，调整时已逐条核对你的时段、培训和上限。")
    elif decided == "only":
        lines.append("当时能排这个时段、又在你的时段和上限之内的，只有你一位。")
    elif decided == "fair":
        lines.append(f"排这个班之前，你本周已排 {why.get('loadBefore', 0) / 60:g} 小时，目标 {why.get('target', 0) / 60:g} 小时；"
                     f"在另外 {why.get('rivals', 0)} 位也能排的伙伴里，你离目标最远，所以先排你。")
    elif decided in ("cover", "over", "overstaff"):
        lines.append(f"你能一次排满这段需要的时间，少换人。另外 {why.get('rivals', 0)} 位伙伴也能排，但要分成更短的班。")
    elif decided == "pref":
        lines.append("你选过偏好这个岗位或这个时段，同等条件下先排你。")
    elif decided == "extend":
        lines.append("你前面正好有一个同岗位的班，顺延下去可以少一次交接。")
    elif decided == "id":
        lines.append("几位伙伴条件完全相同，按编号顺序排到了你。")
    elif decided == "lookahead":
        lines.append("系统往后多看了几步：这样排，后面的时段也能有人接上，整周的缺口更少。")
    if why.get("extended"):
        lines.append("这个班在排班时顺延过，顺延后仍在你的时段和上限之内。")
    pref = []
    if s in pv["prefStations"]:
        pref.append(f"岗位「{cafe.station_name(s)}」")
    if time_bucket(a) in pv["prefTimes"]:
        pref.append(TIME_WORDS[time_bucket(a)])
    if pref and decided != "pref":
        lines.append("这个班也符合你选的偏好：" + "、".join(pref) + "。")
    day_total = sum(x["end"] - x["start"] for x in week_shifts if x["partner"] == pv["id"] and x["day"] == d)
    week_total = sum(x["end"] - x["start"] for x in week_shifts if x["partner"] == pv["id"])
    lines.append(f"这个班 {(b - a) / 60:g} 小时；你当天共 {day_total / 60:g} 小时（上限 {pv['daily'] / 60:g}），"
                 f"本周共 {week_total / 60:g} 小时（上限 {pv['weekly'] / 60:g}），连续不超过 {pv['maxCont']} 分钟。")
    return {
        "shift": {"day": DAY_NAMES[d], "station": cafe.station_name(s), "start": hm(a), "end": hm(b)},
        "lines": lines,
    }
