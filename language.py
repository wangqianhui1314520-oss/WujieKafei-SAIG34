"""用语规范：界面、文档和 AI 输出都要过这一关。"""
import re

# 不出现残障标签，不用怜悯或励志腔，不把人分成“正常/不正常”。
BANNED = (
    "残疾", "残障", "残废", "残缺", "盲人", "瞎子", "聋", "哑巴", "瘸", "弱智", "智障", "脑瘫",
    "身残志坚", "可怜", "不幸", "克服困难", "励志", "感动", "特殊人群", "病人", "患者",
    "正常人", "健全人", "坐轮椅的", "身体缺陷", "残友", "照顾弱势", "献爱心",
)

CN_DIGIT = re.compile(r"([零一二两三四五六七八九十百]+)(?=位|个|小时|分钟|分|元|天|人|次|门|段|周)")


def banned_in(text):
    return [w for w in BANNED if w in (text or "")]


def numbers_in(text):
    """抽出文字里出现的所有数字（阿拉伯数字，以及“三位”“两小时”这类中文数字）。"""
    from intents import cn_int

    found = set(re.findall(r"\d+(?:\.\d+)?", text or ""))
    for m in CN_DIGIT.finditer(text or ""):
        val = cn_int(m.group(1))
        if val is not None:
            found.add(str(val))
    normalized = set()
    for n in found:
        normalized.add(n)
        if "." in n:
            normalized.add(n.rstrip("0").rstrip("."))
        if n.isdigit():
            normalized.add(str(int(n)))
    return normalized
