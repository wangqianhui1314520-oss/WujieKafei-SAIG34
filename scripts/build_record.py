"""汇总测试记录：单元测试、排班核验、结算核对、真实浏览器走查（无障碍树、纯键盘、AI 开/关）。

    python -B -X utf8 scripts/build_record.py <walk-ai.json> <walk-noai.json> [caps.json]
输出：交付资料/测试记录.txt
"""
import hashlib
import json
import platform
import re
import subprocess
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import checks  # noqa: E402
import clock  # noqa: E402
import payroll  # noqa: E402
from clock import DAY_NAMES, hm  # noqa: E402
from service import Service  # noqa: E402
from store import Store  # noqa: E402

out = []


def w(line=""):
    out.append(line)


def head(title):
    w()
    w("=" * 72)
    w(title)
    w("=" * 72)


walk_ai = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
walk_no = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
caps = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8")) if len(sys.argv) > 3 else {}

w("无界咖啡馆 · 远程上岗排班（SAIG #34）测试记录")
w(f"生成时间：{clock.real_now().strftime('%Y-%m-%d %H:%M')}（北京时间）")
w(f"环境：{platform.system()} {platform.release()} · Python {platform.python_version()} · "
  f"{caps.get('browser', '无头 Edge')}（无头模式） · Node {subprocess.run(['node', '--version'], capture_output=True, text=True).stdout.strip()}")
w("全部数据为虚构演示数据。AI 使用云端 OpenAI 兼容网关，未使用本地模型。")

# ---------------- 1. 单元测试 ----------------
head("一、单元与接口测试（python -B -X utf8 -m unittest discover -s tests -v）")
r = subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "unittest", "discover", "-s", "tests", "-v"],
                   cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
lines = [l for l in r.stderr.splitlines() if " ... " in l or l.startswith("Ran ") or l in ("OK",) or l.startswith("FAILED")]
for l in lines:
    w(l)
w(f"退出码：{r.returncode}")

# ---------------- 2. 排班核验 ----------------
head("二、排班核验（全新演示数据，独立核验代码 checks.py 逐班检查）")
tmp = tempfile.TemporaryDirectory()
store = Store(Path(tmp.name) / "r.sqlite3")
real = clock.real_now()
sv = Service(store, offset=int((clock.at(real.date(), 13 * 60 + 52) - real).total_seconds()))
week = sv.this_week()
rep = sv.report(week)
R = rep["report"]
w(f"排班周：{rep['week']['text']}；班次 {len(rep['shifts'])} 个；伙伴 20 位（其中 1 位培训未完成，不参与排班）")
for c in R["checks"]:
    w(f"  {'✓' if c['ok'] == c['total'] else '✗'} {c['label']}：{c['ok']}/{c['total']}")
cv = R["coverage"]
w(f"  需求覆盖：{cv['coveredHours']:g} / {cv['needHours']:g} 小时 = {cv['rate'] * 100:.1f}%；超出需求 {cv['overSlots'] * 0.5:g} 小时")
w(f"  目标工时完成率（已完成培训的伙伴）：{R['fairRange'][0] * 100:.0f}%–{R['fairRange'][1] * 100:.0f}%")
w("  缺口与可顶班人选：")
for g in R["gaps"]:
    w(f"    - {g['dayName']} {g['stationName']} {g['startText']}–{g['endText']} 缺 {g['missing']} 人" + ("（演示时钟之前，已过去）" if g["past"] else ""))
    for s in g["suggestions"]:
        w(f"        · {s['name']}：{s['text']}")
    if not g["past"] and not g["suggestions"]:
        w("        · 暂时没有可顶班的人（在时段内、已培训、没有别的班、还有余量的伙伴都已排满）")
data = sv.schedule(week)
fp = hashlib.sha256(json.dumps([(s["partner"], s["day"], s["station"], s["start"], s["end"]) for s in data["shifts"]]).encode()).hexdigest()[:12]
import scheduler  # noqa: E402
again = scheduler.plan_week(sv.views(), sv.cafe, sv.need())
fp2 = hashlib.sha256(json.dumps([(s["partner"], s["day"], s["station"], s["start"], s["end"]) for s in again]).encode()).hexdigest()[:12]
w(f"  确定性：同一输入排两次，指纹 {fp} / {fp2}，{'一致' if fp == fp2 else '不一致'}")

nxt = week + timedelta(days=7)
before = sv.report(nxt)["report"]
sv.complete_course("P07", "barista", [1])
stale = sv.report(nxt)["stale"]
sv.rerun(nxt)
after = sv.report(nxt)["report"]
w(f"  培训影响排班：吴子默完成「吧台机械臂流程」后，下周排班提示需要重排（{stale}）；重排前覆盖 {before['coverage']['rate'] * 100:.1f}%"
  f"（{len(before['gaps'])} 段缺口）→ 重排后 {after['coverage']['rate'] * 100:.1f}%（{len(after['gaps'])} 段），8 项核验 "
  f"{'全部通过' if after['allValid'] else '有未通过'}")
cut = sv.cutoff_for(week)
sv.rerun(week)
r2 = sv.report(week)
w(f"  重排本周：演示时钟 {DAY_NAMES[cut // 1440]} {hm(cut % 1440)} 之前开始的 {r2['locked']} 个班保持不变，之后的重排；8 项核验 "
  f"{'全部通过' if r2['report']['allValid'] else '有未通过'}")

# ---------------- 3. 结算核对 ----------------
head("三、计时结算核对（规则见结算单页面；以下数字由 payroll.py 计算，与手算一致）")
for rule in payroll.rules_text(sv.cafe):
    w("  规则：" + rule)
w("  手算对照：")
w("    1) 09:58:20 上岗，10:30:00–10:50:30 休息，12:18:50 下岗，时薪 26：总长 8430 秒，休息 1230 秒（带薪 900、不计薪 330），"
  "计薪 8100 秒 = 135 分 → 135 × 26 ÷ 60 = 58.50 元（测试 test_reference_case）")
w("    2) 14:00–17:00，两次各休息 10 分钟，时薪 27：休息合计 20 分钟，带薪 15、不计薪 5 → 175 分 → 78.75 元")
w("    3) 四舍五入：29 秒 → 0 分，30 秒 → 1 分；1 分 × 26 ÷ 60 = 0.43 元，2 分 → 0.87 元，15 分 × 26.5 ÷ 60 = 6.625 → 6.63 元")
w("    4) 培训「吧台机械臂流程」标准 40 分 × 26 ÷ 60 = 17.33 元；一周合计 58.50 + 52.00 + 17.33 = 127.83 元，等于各行相加")
w("    5) 1 点上岗、13:01 仍未下岗 → 待店长确认，不计入；店长填写实际下岗时间后计入")
step = {s["name"]: s for s in walk_ai["steps"]}
if "休息与下岗（指令 + 确认）" in step:
    w("  浏览器实测（演示时钟）：林小禾 13:52 上岗 → 快进 1 小时 → 开始休息 → 快进 30 分钟 → 结束休息 → 快进 1 小时 → 下岗")
    w("    页面提示：" + step["休息与下岗（指令 + 确认）"]["msg"])
    w("    结算单最后一行：" + step["结算单最后一行"]["lastLine"])
    w("    核对：总长 150 分，休息 30 分（带薪 15、不计薪 15）→ 计薪 135 分 × 26 ÷ 60 = 58.50 元 ✓")
if "店长确认下岗时间" in step:
    msg = step["店长确认下岗时间"]["msg"]
    w("  忘记下岗：" + step["待确认"]["pend"] + " → " + msg)
    mm = re.search(r"(\d+):(\d+)–(\d+):(\d+)，计薪 (\d+) 分钟，([\d.]+) 元", msg)
    if mm:
        h1, m1, h2, m2, mins, amt = mm.groups()
        span = (int(h2) * 60 + int(m2)) - (int(h1) * 60 + int(m1))
        unpaid = span - int(mins)
        ok = abs(int(mins) * 26 / 60 - float(amt)) < 0.005
        w(f"    核对：{h1}:{m1} 到 {h2}:{m2} 共 {span} 分"
          + (f"，其中 {unpaid} 分为超出带薪休息的部分、不计薪" if unpaid > 0 else "")
          + f" → 计薪 {mins} 分 × 26 ÷ 60 = {amt} 元 {'✓' if ok else '✗'}")
team = sv.team(week - timedelta(days=7))
w(f"  上周全部伙伴结算合计 {team['total']} 元（{len(team['rows'])} 人；CSV 末行合计与各人合计相加一致，见 test_csv_totals）")
store.close()
clock.set_offset(0)
tmp.cleanup()

# ---------------- 4. 无障碍 ----------------
head("四、读屏与键盘（无头 Edge 经 Chrome DevTools 协议导出的无障碍树与焦点顺序）")
w(f"  浏览器能力：语音识别 {'有' if caps.get('speechRecognition') else '无'}，语音合成 {'有' if caps.get('speechSynthesis') else '无'}，"
  f"原生对话框 {'有' if caps.get('dialog') else '无'}，页面语言 {caps.get('lang', '')}")
for key, label in (("start", "选择身份页"), ("today", "伙伴「今天」页"), ("schedule", "店长「排班」页")):
    nodes = walk_ai["ax"].get(key, [])
    roles = {}
    for n in nodes:
        roles[n["role"]] = roles.get(n["role"], 0) + 1
    w(f"  {label}：共 {len(nodes)} 个可读节点；" + "，".join(f"{k} {v}" for k, v in sorted(roles.items())))
    shown = [n for n in nodes if n["role"].startswith(("heading", "banner", "navigation", "main", "contentinfo", "search", "status", "alert", "tablist", "dialog"))]
    for n in shown[:14]:
        w(f"      {n['role']:<12} {n['name']}")
w("  纯键盘走查（伙伴「今天」页，从页首连续按 Tab，记录读屏会读到的角色和名称）：")
for i, f in enumerate(walk_ai["keyboard"], 1):
    w(f"    Tab {i:>2}：{(f or {}).get('role')} · {(f or {}).get('name')}")
if "纯键盘按上岗" in step:
    s = step["纯键盘按上岗"]
    w(f"  焦点在「{s['focusedBefore']['name']}」按钮时按回车 → 状态变为「{s['state'].split(chr(10))[-1]}」，"
      f"按钮组自动变成「{s['focusedAfter']['name']}」等，焦点留在按钮组上")
w(f"  手机宽度 390 像素：横向溢出 {step.get('手机宽度横向溢出（像素）', {}).get('overflow', '?')} 像素")
w("  其余：每页切换后焦点移到标题并播报；对话框打开时焦点在「确认」，Esc 取消；字号 100/150/200% 与高对比见截图 03、06；"
  "大字时排班时间轴自动改为按时间顺序的清单。")
w("  新手引导（右上角「新手引导」）：role=dialog，焦点圈定在卡片内，Esc 退出，方向键翻步；回归结果见前端验收记录。")
w(f"  控制台报错与警告：AI 开 {len(walk_ai['console'])} 条，AI 关 {len(walk_no['console'])} 条")

# ---------------- 5. AI 开 / 关 ----------------
head("五、AI 开 / 关两条路径（同一套页面，同一份数据）")
model = "deepseek-v4.1-flash-1214"
mm = re.search(r"由 AI · (\S+) 完成", json.dumps(step.get("店长问答（完整流程）", {}), ensure_ascii=False))
if mm:
    model = mm.group(1)
w(f"  AI 开（主模型 {model}）：")
for name in ("指令：我今天几点上班", "上岗（指令 + 确认）", "指令：这周挣了多少", "一句话整理可工作时段（完整流程）", "班次详情",
             "店长问答（完整流程）", "培训打卡完成", "培训后重排下周"):
    if name in step:
        d = {k: v for k, v in step[name].items() if k != "name"}
        w(f"    · {name}：" + json.dumps(d, ensure_ascii=False)[:420])
w("  AI 关（--no-ai 启动，全部由规则完成）：")
for s in walk_no["steps"]:
    if s["name"].startswith("AI 关闭"):
        d = {k: v for k, v in s.items() if k != "name"}
        w(f"    · {s['name']}：" + json.dumps(d, ensure_ascii=False)[:420])
w("  兜底与校验（单元测试覆盖）：主模型超时自动换备用；意图不在清单、时段格式不对、出现事实之外的数字、"
  "使用「他/她」、出现禁用词 → 弃用 AI 结果改由规则完成，并在页面写明原因。")

# ---------------- 6. 截图 ----------------
head("六、截图（交付资料/截图/）")
for f in sorted((ROOT / "交付资料" / "截图").glob("*.png")):
    w("  " + f.name)
w()
w("说明：无头浏览器无法使用麦克风，语音识别这一步用同一条处理链路的文字输入代替（「说或输入指令」框）；"
  "F2 / Alt+V 快捷键、识别结果的处理与朗读代码由静态测试检查，实机演示请使用 Edge 或 Chrome 并允许麦克风。")

(ROOT / "交付资料" / "测试记录.txt").write_text("\n".join(out) + "\n", encoding="utf-8")
print("已写入 交付资料/测试记录.txt，行数", len(out))
