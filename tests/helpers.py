import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import model  # noqa: E402


def seed_views(extra=None):
    """直接用 data/partners.json 构造排班视图（不经过数据库）。extra: {伙伴编号: [补完成的课程]}"""
    cafe = model.Cafe()
    views = []
    raw = model.load_json("partners.json")
    for p in raw:
        done = set(p["courses"]) | set((extra or {}).get(p["id"], []))
        views.append(model.view(p, done, cafe))
    return cafe, views, cafe.need(cafe.raw["demand"]), raw
