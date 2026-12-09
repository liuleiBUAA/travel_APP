"""经典路线：清单在 travel_guide/config/classic_routes_app.json，内容全部用路线引擎按城市攻略现生成（带缓存）。"""
import json
from functools import lru_cache
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[2] / "travel_guide/config/classic_routes_app.json"


def _routes():
    return json.loads(CONFIG.read_text(encoding="utf-8"))["routes"]


@lru_cache(maxsize=64)
def _generate(rid: str) -> str:
    from main import route_service  # 复用已加载好的引擎
    r = next((x for x in _routes() if x["id"] == rid), None)
    if r is None:
        return ""
    route = route_service.generate_from_cities(r["cities"], force_order=True, force_gateway_departure=False)
    return json.dumps(route, ensure_ascii=False)


def _cover(route):
    for d in route.get("itinerary", []):
        for img in d.get("images") or []:
            return img.get("url") or img.get("local") or img.get("src")
    return None


def get(rid: str):
    raw = _generate(rid)
    if not raw:
        return None
    meta = next(x for x in _routes() if x["id"] == rid)
    route = json.loads(raw)
    # 玩几天 = 去掉引擎自动加的「到达日」「离开日」（飞来飞去那两天）
    play = sum(1 for d in route.get("itinerary", []) if not str(d.get("activity", "")).startswith(("【到达日】", "【离开日】")))
    return {**meta, "total_days": route.get("total_days"), "play_days": play, "route": route, "cover": _cover(route)}


def list_all():
    out = []
    for r in _routes():
        d = get(r["id"])
        out.append({k: d[k] for k in ("id", "name", "area", "cities", "best_months", "total_days", "play_days", "cover")})
    return out
