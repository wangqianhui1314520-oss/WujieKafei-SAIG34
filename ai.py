"""云端大模型（OpenAI 兼容网关）。不用本地模型。

AI 只做四件事：口语时段 → 结构化时段、听不懂的指令 → 意图、把排班理由说成人话、理解并回答店长的问题。
排班和工资始终由规则计算；AI 的每个输出都要通过校验，不通过就改用规则，并在界面上写明由谁回答。
不记录密钥、不记录用户原文、不跟随重定向。

    python -B -X utf8 ai.py --configure   # 隐藏输入，替换 .env 里的密钥
    python -B -X utf8 ai.py --check       # 连通性自检（不打印密钥）
"""
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import language
from clock import DAY_KEYS

ROOT = Path(__file__).resolve().parent
ENV_PATH = ROOT / ".env"
DEFAULT_MODEL = "deepseek-v4.1-flash-1214"
DEFAULT_FALLBACKS = "deepseek-v4.1-flash,qwen3.8-flash"
TOTAL_BUDGET = 30.0


class Unavailable(Exception):
    """AI 没开、没配置、超时或返回了不合格的内容。原因文字可以直接显示给用户。"""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def read_env(path=ENV_PATH):
    values = {}
    try:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            values[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    for k in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL", "LLM_FALLBACK_MODELS", "LLM_TIMEOUT", "LLM_USE_SYSTEM_PROXY"):
        if os.environ.get(k):
            values[k] = os.environ[k]
    return values


class Client:
    def __init__(self, env=None, enabled=True):
        env = env if env is not None else read_env()
        self.base = (env.get("LLM_BASE_URL") or "").rstrip("/")
        self._key = env.get("LLM_API_KEY") or ""
        self.model = env.get("LLM_MODEL") or DEFAULT_MODEL
        self.fallbacks = [m.strip() for m in (env.get("LLM_FALLBACK_MODELS") or DEFAULT_FALLBACKS).split(",") if m.strip()]
        try:
            self.timeout = max(5.0, min(60.0, float(env.get("LLM_TIMEOUT") or 20)))
        except ValueError:
            self.timeout = 20.0
        handlers = [_NoRedirect()]
        if env.get("LLM_USE_SYSTEM_PROXY") != "1":
            handlers.append(urllib.request.ProxyHandler({}))
        self.opener = urllib.request.build_opener(*handlers)
        self.enabled = enabled
        self.lock = threading.Lock()
        self.stats = {"requests": 0, "ok": 0, "failed": 0, "lastModel": None, "lastMs": None, "lastError": None}
        self.transport = None  # 测试时可替换为假的网关

    # ---- 状态 ----
    def configured(self):
        return bool(self.base.startswith("https://") and self._key) or self.transport is not None

    def active(self):
        return self.enabled and self.configured()

    def status(self):
        with self.lock:
            s = dict(self.stats)
        s.update({"enabled": self.enabled, "configured": self.configured(), "model": self.model,
                  "fallbacks": list(self.fallbacks), "active": self.active()})
        return s

    # ---- 调用 ----
    def _post(self, model, messages, max_tokens, json_mode, timeout):
        body = {"model": model, "messages": messages, "temperature": 0.2, "max_tokens": max_tokens, "stream": False}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        if self.transport is not None:
            return self.transport(body, timeout)
        req = urllib.request.Request(
            self.base + "/chat/completions", data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": "Bearer " + self._key, "Content-Type": "application/json"}, method="POST")
        with self.opener.open(req, timeout=timeout) as resp:
            if resp.status != 200:
                raise Unavailable("网关返回异常")
            return json.loads(resp.read(400_000).decode("utf-8"))

    def chat_json(self, system, user, max_tokens=700):
        """返回 (dict, 模型名, 毫秒)。按顺序尝试主模型和备用模型，总时长不超过 30 秒。"""
        if not self.enabled:
            raise Unavailable("AI 已关闭")
        if not self.configured():
            raise Unavailable("没有配置 AI 密钥")
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        deadline = time.monotonic() + TOTAL_BUDGET
        reason = "AI 暂时不可用"
        for model in [self.model] + [m for m in self.fallbacks if m != self.model]:
            left = deadline - time.monotonic()
            if left < 3:
                break
            t0 = time.monotonic()
            with self.lock:
                self.stats["requests"] += 1
            try:
                try:
                    data = self._post(model, messages, max_tokens, True, min(self.timeout, left))
                except urllib.error.HTTPError as e:
                    if e.code != 400:
                        raise
                    data = self._post(model, messages, max_tokens, False, min(self.timeout, deadline - time.monotonic()))
                choice = (data.get("choices") or [{}])[0]
                content = (choice.get("message") or {}).get("content") or ""
                if not content.strip() and choice.get("finish_reason") == "length":
                    raise Unavailable("AI 输出被截断")
                obj = parse_json(content)
                ms = int((time.monotonic() - t0) * 1000)
                with self.lock:
                    self.stats.update(ok=self.stats["ok"] + 1, lastModel=model, lastMs=ms, lastError=None)
                return obj, model, ms
            except urllib.error.HTTPError as e:
                reason = {401: "AI 密钥未通过验证", 402: "AI 账户余额不足", 429: "AI 请求过于频繁"}.get(e.code, f"AI 网关返回 {e.code}")
            except (TimeoutError, OSError):
                reason = "AI 连接超时"
            except (ValueError, KeyError, TypeError, IndexError, Unavailable):
                reason = "AI 返回的内容无法解析"
            with self.lock:
                self.stats.update(failed=self.stats["failed"] + 1, lastError=reason)
        raise Unavailable(reason)


def parse_json(text):
    text = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    if not text.startswith("{"):
        a, b = text.find("{"), text.rfind("}")
        if a < 0 or b <= a:
            raise ValueError("no json")
        text = text[a:b + 1]
    obj = json.loads(text)
    if not isinstance(obj, dict):
        raise ValueError("not an object")
    return obj


TIME_RE = re.compile(r"^([01]?\d|2[0-4]):([0-5]\d)$")


def _valid_time(t):
    m = TIME_RE.match(str(t))
    return bool(m) and (int(m.group(1)) < 24 or m.group(2) == "00")


# ---------------- 四个 AI 功能 ----------------
def parse_availability(client, text, today_name):
    system = (
        "你是无界咖啡馆的排班助手。把伙伴口述的可工作时段整理成 JSON。规则：只依据原话，不推测、不补充；"
        "营业时间 09:00–21:00；时间用 24 小时制 HH:MM；只写原话提到的天；明确说不行、没空、休息的天写空数组；"
        "说“其他时间没空”时，把没提到的天都写空数组；听不明白的片段放进 unclear。"
        '输出：{"days":{"mon":[["14:00","18:00"]],"sat":[]},"unclear":[],"note":"一句话复述"}。'
        "days 的键只能是 mon tue wed thu fri sat sun。"
    )
    obj, model, ms = client.chat_json(system, f"今天是{today_name}。伙伴原话：{text}", max_tokens=1500)
    days = obj.get("days")
    if not isinstance(days, dict):
        raise Unavailable("AI 返回的时段格式不对")
    clean = {}
    for k, spans in days.items():
        if k not in DAY_KEYS or not isinstance(spans, list):
            raise Unavailable("AI 返回的时段格式不对")
        out = []
        for pair in spans:
            if not (isinstance(pair, list) and len(pair) == 2 and all(_valid_time(x) for x in pair)):
                raise Unavailable("AI 返回的时段格式不对")
            out.append([str(pair[0]).zfill(5), str(pair[1]).zfill(5)])
        clean[k] = out
    unclear = [str(x)[:60] for x in (obj.get("unclear") or []) if str(x).strip()][:5]
    note = str(obj.get("note") or "")[:120]
    if language.banned_in(note):
        note = ""
    return {"days": clean, "unclear": unclear, "note": note}, model, ms


def classify(client, text, intents_map):
    lines = "\n".join(f"{k}：{v}" for k, v in intents_map.items() if k not in ("confirm", "cancel"))
    system = (
        "你是无界咖啡馆工作台的指令助手。把用户的一句话归到下面某一个指令；拿不准就选 unknown。"
        "不要执行任何操作，只做归类。\n" + lines +
        '\n输出：{"intent":"指令名或 unknown"}'
    )
    obj, model, ms = client.chat_json(system, text, max_tokens=800)
    intent = str(obj.get("intent") or "unknown").strip()
    if intent != "unknown" and intent not in intents_map:
        raise Unavailable("AI 给出的指令不在清单里")
    return intent, model, ms


def parse_question(client, text, names, today_index):
    system = (
        "你是无界咖啡馆店长的排班问答助手。先把问题理解成结构化查询，不要回答。"
        "type 只能是 cover（谁能顶班/谁有空）、working（谁在班）、gaps（哪些班没排满）、training（谁还没完成培训）、"
        "hours（某位伙伴本周排了多少小时）、pay（某位伙伴本周收入）、unknown。"
        "days 用 0–6 表示周一到周日；start/end 用 HH:MM（上午 09:00–12:00，下午 13:00–18:00，晚上 18:00–21:00），没提到就写 null；"
        "station 只能是 greet（迎宾点单）、deliver（送餐）、barista（吧台机械臂）或 null；partner 写伙伴全名或 null。"
        f"伙伴名单：{'、'.join(names)}。今天是第 {today_index} 天（0=周一）。"
        '输出：{"type":"cover","days":[1],"start":"13:00","end":"18:00","station":null,"partner":null}'
    )
    obj, model, ms = client.chat_json(system, text, max_tokens=1000)
    q = {"type": str(obj.get("type") or "unknown"), "days": [], "start": None, "end": None, "station": None, "partner": None}
    if q["type"] not in ("cover", "working", "gaps", "training", "hours", "pay", "unknown"):
        raise Unavailable("AI 的问题类型不在清单里")
    days = obj.get("days") or []
    if not isinstance(days, list) or not all(isinstance(d, int) and 0 <= d <= 6 for d in days):
        raise Unavailable("AI 的日期格式不对")
    q["days"] = days[:7]
    for k in ("start", "end"):
        v = obj.get(k)
        if v not in (None, "", "null"):
            if not _valid_time(v):
                raise Unavailable("AI 的时间格式不对")
            h, m = str(v).split(":")
            q[k] = int(h) * 60 + int(m)
    if q["start"] is not None and q["end"] is not None and q["end"] <= q["start"]:
        q["start"] = q["end"] = None
    st = obj.get("station")
    if st not in (None, "", "null"):
        if st not in ("greet", "deliver", "barista"):
            raise Unavailable("AI 的岗位不在清单里")
        q["station"] = st
    q["partnerName"] = obj.get("partner") if obj.get("partner") in names else None
    return q, model, ms


def phrase(client, purpose, facts):
    """把规则算出的事实说成 2–3 句话。新出现的数字、禁用词、感叹号都会被拒用。"""
    system = (
        f"你是无界咖啡馆的排班助手，任务：{purpose}。只用给定事实，用 2–3 句平实的中文回答；"
        "称呼对方为“你”；提到伙伴时直接用名字，不用“他”或“她”，不猜测性别；"
        "数字一律用阿拉伯数字并照抄事实里的写法；不要加入事实里没有的数字、人名、承诺或建议；"
        "不用感叹号，不用怜悯或励志的语气，不提任何健康或身体状况。"
        '输出：{"text":"……"}'
    )
    body = "事实：\n" + "\n".join("- " + f for f in facts)
    obj, model, ms = client.chat_json(system, body, max_tokens=1500)
    text = str(obj.get("text") or "").strip()
    if not text or len(text) > 400:
        raise Unavailable("AI 的回答为空或过长")
    if "!" in text or "！" in text or language.banned_in(text):
        raise Unavailable("AI 的措辞不符合用语规范")
    if re.search(r"[他她](?!们)", text):
        raise Unavailable("AI 用了性别代词，改由规则回答")
    allowed = language.numbers_in("\n".join(facts))
    extra = [n for n in language.numbers_in(text) if n not in allowed]
    if extra:
        raise Unavailable("AI 的回答里出现了事实之外的数字")
    return text, model, ms


# ---------------- 命令行 ----------------
def _configure():
    import getpass

    env_lines = ENV_PATH.read_text(encoding="utf-8").splitlines() if ENV_PATH.exists() else []
    current = read_env()
    base = input(f"网关地址（直接回车保留 {current.get('LLM_BASE_URL') or '未设置'}）：").strip() or current.get("LLM_BASE_URL", "")
    if not base.startswith("https://"):
        print("网关地址需要以 https:// 开头。未做修改。")
        return 1
    key = getpass.getpass("新的密钥（输入时不显示，直接回车保留原密钥）：").strip() or current.get("LLM_API_KEY", "")
    if not key:
        print("没有密钥。未做修改。")
        return 1
    want = {"LLM_BASE_URL": base, "LLM_API_KEY": key,
            "LLM_MODEL": current.get("LLM_MODEL") or DEFAULT_MODEL,
            "LLM_FALLBACK_MODELS": current.get("LLM_FALLBACK_MODELS") or DEFAULT_FALLBACKS,
            "LLM_TIMEOUT": current.get("LLM_TIMEOUT") or "20"}
    out, seen = [], set()
    for line in env_lines:
        k = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else None
        if k in want:
            out.append(f"{k}={want[k]}")
            seen.add(k)
        else:
            out.append(line)
    for k, v in want.items():
        if k not in seen:
            out.append(f"{k}={v}")
    tmp = ENV_PATH.with_suffix(".tmp")
    tmp.write_text("\n".join(out) + "\n", encoding="utf-8")
    os.replace(tmp, ENV_PATH)
    print("已写入 .env（密钥未显示）。重新启动「启动无界排班.cmd」后生效。")
    return 0


def _check():
    c = Client()
    if not c.configured():
        print("没有配置 AI。运行「配置AI.cmd」填写网关地址和密钥。")
        return 1
    try:
        obj, model, ms = c.chat_json('只输出 JSON：{"ok":true}', "连通性自检", max_tokens=20)
        print(f"AI 可用：{model}，{ms} 毫秒，返回 {json.dumps(obj, ensure_ascii=False)}")
        return 0
    except Unavailable as e:
        print("AI 不可用：", e)
        return 2


if __name__ == "__main__":
    if "--configure" in sys.argv:
        sys.exit(_configure())
    if "--check" in sys.argv:
        sys.exit(_check())
    print(__doc__)
